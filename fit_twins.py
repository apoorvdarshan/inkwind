"""Matched controls from the fitted surface, for the lasagna winding check.

Every pair on one of our text lines is a claim the fitted spiral also makes:
the mesh is one continuous surface, so two mesh points a whole number of turns
apart are that many windings apart. To see whether the text lines add or
remove errors, each line pair gets two twins on the same mesh:

  row twin     same start P, then along P's own mesh row until the angle around
               the umbilicus has advanced by the same k turns (the fit's claim
               without the text line's path)
  random twin  a random mesh point in the same stretch at about the same radius,
               then k turns along its row (the fit's claim where no text was
               used to choose the place)

All three groups are scored by the same lasagna counter.

  uv run python fit_twins.py --out ~/vesuvius/work/lasagna-twins.json
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import tifffile

from ctlib import LASAGNA_COS, RemoteZarr, Umbilicus
from export_pcl import bilinear, bridge_row_gaps
from lasagna_check import MIN_EXT_L0, OFFSET_L0, VARIANTS, count

HOME = Path.home() / "vesuvius"
SPIRAL = HOME / "data" / "PHercParis4" / "spiral"
DATA = WORK = None   # set from --gen in main()


class Mesh:
    def __init__(self, seg: str):
        d = DATA / seg / "mesh-2.4um"
        x, y, z = (tifffile.imread(d / f"{a}.tif").astype(np.float32) for a in "xyz")
        self.valid = (x != -1) & np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
        self.xyz = np.stack([x, y, z], axis=-1)
        bridge_row_gaps(self.xyz, self.valid)
        self.h, self.w = x.shape

    def at(self, r: np.ndarray, c: np.ndarray):
        """Bilinear xyz at fractional grid positions, in 9.6 um voxels; ok mask."""
        p, ok = bilinear(self.xyz, self.valid, np.asarray(r, float), np.asarray(c, float))
        return p / 4.0, ok


def walk_turns(mesh: Mesh, umb: Umbilicus, r: float, c: float, k: int, direction: int, want_sign: float):
    """From (r, c), move along the row in +/-1 col steps until the unwrapped angle has
    changed by want_sign * 2 pi k. Returns the end point (9.6 um xyz) or None at a hole."""
    p0, ok0 = mesh.at([r], [c])
    if not ok0[0]:
        return None
    th0 = umb.theta(p0)[0]
    need = 2 * np.pi * k
    step = 400  # look ahead in chunks of columns
    cols_done, prev_th, prev_c, acc = 0, th0, c, 0.0
    while True:
        cs = c + direction * (np.arange(cols_done + 1, cols_done + step + 1, dtype=float))
        if (cs < 0).any() or (cs > mesh.w - 1).any():
            cs = cs[(cs >= 0) & (cs <= mesh.w - 1)]
            if not len(cs):
                return None
        p, ok = mesh.at(np.full(len(cs), r), cs)
        if not ok.all():
            bad = int(np.argmin(ok))
            cs, p = cs[:bad], p[:bad]
            hole = True
        else:
            hole = False
        if len(cs):
            th = umb.theta(p)
            d = np.diff(np.unwrap(np.r_[prev_th, th]))
            run = acc + np.cumsum(d) * want_sign
            hit = np.nonzero(run >= need)[0]
            if len(hit):
                i = int(hit[0])
                a_prev = acc if i == 0 else run[i - 1]
                c_prev = prev_c if i == 0 else cs[i - 1]
                f = (need - a_prev) / max(run[i] - a_prev, 1e-9)
                ce = c_prev + f * (cs[i] - c_prev)
                q, okq = mesh.at([r], [ce])
                return q[0] if okq[0] else None
            acc, prev_th, prev_c = run[-1], th[-1], cs[-1]
        if hole or len(cs) < step:
            return None
        cols_done += step


def line_pairs_rc(seg: str, umb: Umbilicus, ks=(1, 2, 3), step_turns: float = 0.25):
    """Same pairs as lasagna_check.line_pairs, carrying each P's mesh (row, col)."""
    pcl = json.load(open(WORK / f"{seg}-inkwind-same_windings.json"))
    rc = json.load(open(WORK / f"{seg}-inkwind-mesh_rc.json"))["collections"]
    out = []
    for cid, c in pcl["collections"].items():
        ids = sorted(c["points"], key=int)
        pts = np.array([c["points"][i]["p"] for i in ids], float)
        RC = np.array(rc[cid], float)
        if len(pts) < 2:
            continue
        th = np.unwrap(umb.theta(pts))
        sign = 1.0 if th[-1] >= th[0] else -1.0
        mono = np.maximum.accumulate(th * sign)
        keep = np.r_[True, np.diff(mono) > 1e-9]
        mono, P3, R2 = mono[keep], pts[keep], RC[keep]
        span = mono[-1] - mono[0]
        direction = 1 if RC[-1, 1] >= RC[0, 1] else -1
        for k in ks:
            need = 2 * np.pi * k
            if span < need:
                continue
            for a in np.arange(mono[0], mono[-1] - need + 1e-9, 2 * np.pi * step_turns):
                p = [float(np.interp(a, mono, P3[:, j])) for j in range(3)]
                q = [float(np.interp(a + need, mono, P3[:, j])) for j in range(3)]
                r0 = float(np.interp(a, mono, R2[:, 0]))
                c0 = float(np.interp(a, mono, R2[:, 1]))
                out.append({"source": "ours", "segment": seg, "collection": c.get("name", cid), "k": k,
                            "p": p, "q": q, "rc": [r0, c0], "direction": direction, "sign": sign})
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gen", default="gen0623", help="generation folder under data/PHercParis4 and work/")
    ap.add_argument("--check", default=None, help="lasagna_check.py output, to pick segments (default WORK/<gen>/lasagna-check.json)")
    ap.add_argument("--random-per-pair", type=int, default=3)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    global DATA, WORK
    DATA = HOME / "data" / "PHercParis4" / args.gen
    WORK = HOME / "work" / args.gen
    if args.check is None:
        args.check = str(WORK / "lasagna-check.json")

    umb = Umbilicus(SPIRAL / "umbilicus.json")
    zr = RemoteZarr(LASAGNA_COS, level=3, level_scale=8)
    segs = sorted({p["segment"] for p in json.load(open(args.check))["pairs"] if p["source"] == "ours"})
    rng = np.random.default_rng(0)
    groups = {"line": [], "row_twin": [], "random_twin": []}
    for seg in segs:
        t0 = time.time()
        mesh = Mesh(seg)
        lp = line_pairs_rc(seg, umb)
        # radius of a coarse sample of mesh vertices, for radius-matched random starts
        rr, cc = np.nonzero(mesh.valid[::4, ::4])
        rr, cc = rr * 4, cc * 4
        pc = mesh.xyz[rr, cc] / 4.0
        rad = umb.radius_um(pc)
        for p in lp:
            groups["line"].append(p)
            q = walk_turns(mesh, umb, p["rc"][0], p["rc"][1], p["k"], p["direction"], p["sign"])
            if q is not None:
                groups["row_twin"].append({**p, "source": "row_twin", "q": q.tolist()})
            r_p = float(umb.radius_um(np.array(p["p"]))[0])
            cand = np.nonzero(np.abs(rad - r_p) < 0.08 * r_p)[0]
            got, tries = 0, 0
            while got < args.random_per_pair and tries < 40 and len(cand):
                tries += 1
                i = int(rng.choice(cand))
                r0, c0 = float(rr[i]) + rng.random(), float(cc[i]) + rng.random()
                p0, ok0 = mesh.at([r0], [c0])
                if not ok0[0]:
                    continue
                q = walk_turns(mesh, umb, r0, c0, p["k"], p["direction"], p["sign"])
                if q is None:
                    continue
                groups["random_twin"].append({"source": "random_twin", "segment": seg, "collection": f"random_{len(groups['random_twin'])}",
                                              "k": p["k"], "p": p0[0].tolist(), "q": q.tolist(), "matched_to": p["collection"],
                                              "rc": [r0, c0]})
                got += 1
        print(f"{seg}: {len(lp)} line pairs, twins so far row {len(groups['row_twin'])} random {len(groups['random_twin'])} "
              f"({time.time() - t0:.0f} s)", flush=True)
        del mesh

    allp = [p for g in groups.values() for p in g]
    keys = set()
    for p in allp:
        P = np.array(p["p"])[[2, 1, 0]] * 4.0
        Q = np.array(p["q"])[[2, 1, 0]] * 4.0
        L = np.linalg.norm(Q - P)
        ext = max(0.75 * L, MIN_EXT_L0)
        u = (Q - P) / max(L, 1e-6)
        ends = np.array([P - ext * u, Q + ext * u]) / zr.scale
        pad = OFFSET_L0 / zr.scale + 2
        keys.update(zr.chunk_keys(ends.min(0) - pad, ends.max(0) + pad))
    zr.prefetch(sorted(keys), workers=32)
    print(f"{len(keys)} lasagna chunks ready ({zr.fetched_bytes / 1e6:.0f} MB new)")
    for p in allp:
        p.update(count(zr, p["p"], p["q"]))
        p["radius_um"] = round(float(umb.radius_um(np.array(p["p"]))[0]))
        p["dz_um"] = round(abs(p["q"][2] - p["p"][2]) * 9.6, 1)

    v = "vote5_hilbert"
    print(f"\nlasagna agreement ({v}):")
    for g, rows in groups.items():
        m = [r for r in rows if r.get(v) is not None]
        for k in (1, 2):
            mk = [r for r in m if r["k"] == k]
            if mk:
                a = np.mean([round(r[v]) == k for r in mk])
                print(f"  {g:12s} k={k}: {100 * a:5.1f}% of {len(mk):4d}   median |dz| {np.median([r['dz_um'] for r in mk]):5.0f} um   "
                      f"ends on papyrus (cos>=0.5) {100 * np.mean([min(r['cos_p'], r['cos_q']) >= 0.5 for r in mk]):4.0f}%")
    json.dump({"groups": groups, "variant": v}, open(args.out, "w"), indent=1)
    print("wrote", args.out)


if __name__ == "__main__":
    main()
