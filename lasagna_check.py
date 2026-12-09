"""Count windings between point pairs with the lasagna layer phase.

Lasagna is a 3D U-Net that reads only the CT and predicts a periodic field,
cos, that runs through one full period per winding (stored 0..255 for 0..1).
For two points, the number of periods between them along a straight segment
is a CT-only estimate of how many windings apart they are. Unlike counting
bright layers or predicted surfaces, the period count is meant to skip
delamination gaps, kollesis overlaps and phase-contrast fringes, which add
layers but not windings.

The counter is measured first on human relative-winding pairs (same z slice,
labels k = 1, 2, 3 apart), then applied to pairs from our text lines: two points
on one line whose unwrapped angle around the umbilicus differs by exactly k
full turns, which the line claims are k windings apart.

Two estimators, both blind to k:
  crossings  periods between P and Q from the mid-level up-crossings of the
             profile, with hysteresis, phase interpolated linearly between them
  hilbert    unwrapped phase of the analytic signal of the profile

Caveat on independence: lasagna never saw the ink or the text, but the spiral
fit can use lasagna's normals as a soft loss, so agreement on our pairs is not
fully independent of the fit our lines were rendered from. The human pairs
calibrate the counter itself.
"""

from __future__ import annotations

import argparse
import glob
import json
import time
from pathlib import Path

import numpy as np
from scipy.signal import hilbert

from ctlib import LASAGNA_COS, RemoteZarr, Umbilicus, human_pairs

STEP_L0 = 2.0          # profile sample spacing, level-0 voxels (4.8 um)
MIN_EXT_L0 = 320.0     # extend the profile at least this far past each end (768 um)


def line_pairs(pcl_path: str, umb: Umbilicus, ks=(1, 2, 3), step_turns: float = 0.25) -> list[dict]:
    """Pairs on one text line whose unwrapped angles differ by exactly k turns."""
    out = []
    pcl = json.load(open(pcl_path))
    seg = Path(pcl_path).name.split("-inkwind")[0]
    for cid, c in pcl["collections"].items():
        ids = sorted(c["points"], key=int)
        pts = np.array([c["points"][i]["p"] for i in ids], float)
        if len(pts) < 2:
            continue
        th = np.unwrap(umb.theta(pts))
        sign = 1.0 if th[-1] >= th[0] else -1.0
        mono = np.maximum.accumulate(th * sign)          # angle along the line, made monotone
        keep = np.r_[True, np.diff(mono) > 1e-9]
        mono, P3 = mono[keep], pts[keep]
        span = mono[-1] - mono[0]
        for k in ks:
            need = 2 * np.pi * k
            if span < need:
                continue
            for a in np.arange(mono[0], mono[-1] - need + 1e-9, 2 * np.pi * step_turns):
                p = np.array([np.interp(a, mono, P3[:, j]) for j in range(3)])
                q = np.array([np.interp(a + need, mono, P3[:, j]) for j in range(3)])
                out.append({"source": "ours", "segment": seg, "collection": c.get("name", cid), "k": k,
                            "p": p.tolist(), "q": q.tolist()})
    return out


def up_crossings(t: np.ndarray, s: np.ndarray, h: float) -> np.ndarray:
    """Upward zero crossings of s that go from below -h to above +h."""
    ups, low, last = [], False, None
    for i in range(1, len(s)):
        if s[i - 1] < 0 <= s[i]:
            last = t[i - 1] + (0 - s[i - 1]) / (s[i] - s[i - 1]) * (t[i] - t[i - 1])
        if s[i] < -h:
            low, last = True, None
        elif s[i] > h and low and last is not None:
            ups.append(last)
            low, last = False, None
    return np.array(ups)


def phase_at(ups: np.ndarray, x: float) -> float | None:
    i = np.searchsorted(ups, x, side="right") - 1
    if i < 0 or i + 1 >= len(ups):
        return None
    return i + (x - ups[i]) / (ups[i + 1] - ups[i])


def normalized(c: np.ndarray, win: int) -> np.ndarray:
    """Remove the local mean and divide by the local amplitude (moving windows)."""
    from scipy.ndimage import uniform_filter1d
    m = uniform_filter1d(c, win, mode="nearest")
    a = np.sqrt(uniform_filter1d((c - m) ** 2, win, mode="nearest")) + 1e-3
    return (c - m) / (2 * a)


def est_crossings(t, c, L, h=0.08, norm_win=0):
    s = normalized(c, norm_win) if norm_win else c - 0.5
    ups = up_crossings(t, s, h)
    a, b = phase_at(ups, 0.0), phase_at(ups, L)
    return None if a is None or b is None else abs(b - a)


def est_hilbert(t, c, L):
    s = c - c.mean()
    ph = np.unwrap(np.angle(hilbert(s)))
    return abs(np.interp(L, t, ph) - np.interp(0.0, t, ph)) / (2 * np.pi)


def vote(values):
    v = [x for x in values if x is not None]
    return float(np.median(v)) if len(v) >= 3 else None


# every variant is blind to k; the one used for our pairs is chosen on human pairs only
VARIANTS = {
    "cross_h08": lambda t, C, L: est_crossings(t, C[0], L, 0.08),
    "cross_h04": lambda t, C, L: est_crossings(t, C[0], L, 0.04),
    "cross_norm": lambda t, C, L: est_crossings(t, C[0], L, 0.15, norm_win=int(400 / (STEP_L0 * 2.4))),
    "hilbert": lambda t, C, L: est_hilbert(t, C[0], L),
    "vote5_cross_h08": lambda t, C, L: vote([est_crossings(t, c, L, 0.08) for c in C]),
    "vote5_cross_h04": lambda t, C, L: vote([est_crossings(t, c, L, 0.04) for c in C]),
    "vote5_cross_norm": lambda t, C, L: vote([est_crossings(t, c, L, 0.15, norm_win=int(400 / (STEP_L0 * 2.4))) for c in C]),
    "vote5_hilbert": lambda t, C, L: vote([est_hilbert(t, c, L) for c in C]),
}
OFFSET_L0 = 24.0   # parallel profiles: shifted 58 um up/down (along z) and sideways


def profiles(zr: RemoteZarr, p_xyz, q_xyz):
    """Five parallel cos profiles along P-Q: the segment itself, then shifted
    along z and along the horizontal direction across it. Sheets are roughly
    parallel to z, so each shift keeps both ends on their own sheets."""
    P = np.array(p_xyz, float)[[2, 1, 0]] * 4.0       # level-0 z, y, x
    Q = np.array(q_xyz, float)[[2, 1, 0]] * 4.0
    L = float(np.linalg.norm(Q - P))
    if L < 1e-6:
        return None, None, 0.0
    u = (Q - P) / L
    side = np.array([0.0, u[2], -u[1]])
    side = side / (np.linalg.norm(side) + 1e-9)
    offs = [np.zeros(3), np.array([OFFSET_L0, 0, 0]), np.array([-OFFSET_L0, 0, 0]), OFFSET_L0 * side, -OFFSET_L0 * side]
    ext = max(0.75 * L, MIN_EXT_L0)
    t = np.arange(-ext, L + ext + 1e-9, STEP_L0)
    base = P[None, :] + t[:, None] * u[None, :]
    pts = np.concatenate([base + o[None, :] for o in offs])
    C = (zr.sample(pts) / 255.0).reshape(len(offs), len(t))
    return t, C, L


def count(zr: RemoteZarr, p_xyz, q_xyz) -> dict:
    t, C, L = profiles(zr, p_xyz, q_xyz)
    if t is None:
        return {"length_um": 0.0, **{k: None for k in VARIANTS}}
    out = {"length_um": round(L * 2.4, 1), "cos_p": round(float(np.interp(0.0, t, C[0])), 3),
           "cos_q": round(float(np.interp(L, t, C[0])), 3), "valid": round(float(np.mean(C > 0)), 3)}
    for name, fn in VARIANTS.items():
        v = fn(t, C, L)
        out[name] = None if v is None else round(float(v), 3)
    return out


def summarize(rows: list[dict], variant: str) -> dict:
    out = {}
    for k in sorted({r["k"] for r in rows}):
        rk = [r for r in rows if r["k"] == k]
        est = np.array([r[variant] for r in rk if r.get(variant) is not None], float)
        out[str(k)] = {"n": len(rk), "measured": int(len(est)), "exact": int(np.sum(np.round(est) == k)),
                       "exact_pct": round(100 * float(np.mean(np.round(est) == k)), 1) if len(est) else None,
                       "fewer": int(np.sum(np.round(est) < k)), "more": int(np.sum(np.round(est) > k))}
    return out


def table(rows: list[dict], label: str) -> None:
    ks = sorted({r["k"] for r in rows})
    print(f"  {label}: " + "  ".join(f"k={k} n={sum(r['k'] == k for r in rows)}" for k in ks))
    for v in VARIANTS:
        s = summarize(rows, v)
        cells = "  ".join(f"k={k}: {s[str(k)]['exact_pct']:5.1f}% of {s[str(k)]['measured']:4d}" for k in ks if s[str(k)]["measured"])
        allm = sum(s[str(k)]["measured"] for k in ks)
        alle = sum(s[str(k)]["exact"] for k in ks)
        print(f"    {v:18s} {cells}   all {100 * alle / max(allm, 1):5.1f}% of {allm} measured / {len(rows)}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--human", help="relative_windings.json (human labels)")
    ap.add_argument("--pcl", nargs="*", default=[], help="our *-inkwind-same_windings.json files (globs ok)")
    ap.add_argument("--umbilicus", required=True)
    ap.add_argument("--ks", default="1,2,3")
    ap.add_argument("--max-human", type=int, default=0, help="subsample human pairs (0 = all)")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    ks = tuple(int(v) for v in args.ks.split(","))
    umb = Umbilicus(args.umbilicus)
    zr = RemoteZarr(LASAGNA_COS, level=3, level_scale=8)

    pairs = []
    if args.human:
        hp = human_pairs(args.human, ks)
        if args.max_human and len(hp) > args.max_human:
            rng = np.random.default_rng(0)
            hp = [hp[i] for i in sorted(rng.choice(len(hp), args.max_human, replace=False))]
        pairs += hp
    for pat in args.pcl:
        for f in sorted(glob.glob(pat)):
            pairs += line_pairs(f, umb, ks)
    print(f"{sum(p['source'] == 'human' for p in pairs)} human pairs, {sum(p['source'] == 'ours' for p in pairs)} pairs from our lines")

    # fetch every chunk the profiles touch, in parallel, before measuring
    keys = set()
    for p in pairs:
        P = np.array(p["p"])[[2, 1, 0]] * 4.0
        Q = np.array(p["q"])[[2, 1, 0]] * 4.0
        L = np.linalg.norm(Q - P)
        ext = max(0.75 * L, MIN_EXT_L0)
        u = (Q - P) / max(L, 1e-6)
        ends = np.array([P - ext * u, Q + ext * u]) / zr.scale
        pad = OFFSET_L0 / zr.scale + 2
        keys.update(zr.chunk_keys(ends.min(0) - pad, ends.max(0) + pad))
    t0 = time.time()
    zr.prefetch(sorted(keys), workers=32)
    print(f"{len(keys)} lasagna chunks ready ({zr.fetched_bytes / 1e6:.0f} MB downloaded) in {time.time() - t0:.0f} s")

    t0 = time.time()
    for n, p in enumerate(pairs):
        p.update(count(zr, p["p"], p["q"]))
        if n and n % 1000 == 0:
            print(f"  measured {n}/{len(pairs)} pairs ({time.time() - t0:.0f} s)", flush=True)
        p["radius_um"] = round(float(umb.radius_um(np.array(p["p"]))[0]))

    summary = {}
    for src in ("human", "ours"):
        rows = [p for p in pairs if p["source"] == src]
        if rows:
            table(rows, src)
            summary[src] = {v: summarize(rows, v) for v in VARIANTS}
    json.dump({"summary": summary, "pairs": pairs, "lasagna_cos": LASAGNA_COS + "/3",
               "variants": list(VARIANTS), "offset_l0": OFFSET_L0, "step_l0": STEP_L0}, open(args.out, "w"), indent=1)
    print("wrote", args.out)


if __name__ == "__main__":
    main()
