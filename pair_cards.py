"""Picture cards for checked point pairs, for a person to judge by eye.

Each card is a vertical cut through the raw CT that contains both points P and
Q: across the papyrus layers horizontally, along the scroll axis (z)
vertically. Layers run roughly parallel to z, so they show as near-vertical
bands. One thin blue line per winding marks where lasagna's layer phase rises
through mid-level going from P towards Q, so the blue lines the red P-Q path
crosses are lasagna's count. P and Q are marked.

  uv run python pair_cards.py ~/vesuvius/work/lasagna-check.json --source ours \
      --variant vote5_cross_h08 --which disagree --limit 30 --out site/data/cards
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from ctlib import LASAGNA_COS, RAW_CT, RemoteZarr  # noqa: E402

PX_L0 = 2.0          # card pixel = 2 level-0 voxels = 4.8 um
MARGIN_UM = 420.0    # context beyond P and Q, across the layers
ZPAD_UM = 300.0      # context above and below


def plane(p_xyz, q_xyz):
    """Origin P, horizontal unit vector h towards Q, and Q's (a, b) in that plane, all level-0 z, y, x."""
    P = np.array(p_xyz, float)[[2, 1, 0]] * 4.0
    Q = np.array(q_xyz, float)[[2, 1, 0]] * 4.0
    d = Q - P
    h = np.array([0.0, d[1], d[2]])
    h /= np.linalg.norm(h) + 1e-9
    return P, h, (float(d @ h), float(d[0]))


def render(pair: dict, variant: str, raw: RemoteZarr, cos: RemoteZarr, out: Path, clean: bool = False) -> None:
    P, h, (aq, bq) = plane(pair["p"], pair["q"])
    m, zp = MARGIN_UM / 2.4, ZPAD_UM / 2.4
    a = np.arange(min(0, aq) - m, max(0, aq) + m, PX_L0)
    b = np.arange(max(0, bq) + zp, min(0, bq) - zp, -PX_L0)          # top of the card = larger z
    A, Bv = np.meshgrid(a, b)
    pts = P[None, :] + A.reshape(-1, 1) * h[None, :] + Bv.reshape(-1, 1) * np.array([1.0, 0, 0])[None, :]
    ct = raw.sample(pts).reshape(A.shape)
    cs = cos.sample(pts).reshape(A.shape) / 255.0
    lo, hi = np.percentile(ct[ct > 0], [1, 99.5]) if np.any(ct > 0) else (0, 255)

    est = pair.get(variant)
    claim = pair["k"]
    agree = est is not None and round(est) == claim
    # one line per winding: mid-level crossings where the phase rises in the P -> Q direction
    rising = np.gradient(cs, axis=1) * (1 if aq >= 0 else -1) > 0
    one_per_winding = np.where(rising, cs - 0.5, np.nan)
    if clean:
        fig = plt.figure(figsize=(6.4, 6.4 * len(b) / len(a)), dpi=150)
        ax = fig.add_axes((0, 0, 1, 1))
    else:
        fig, ax = plt.subplots(figsize=(6.4, 6.4 * len(b) / len(a) + 1.0), dpi=150, layout="constrained")
    fig.patch.set_facecolor("#0b0c0e")
    ax.imshow(ct, cmap="gray", vmin=lo, vmax=hi, extent=(a[0] * 2.4, a[-1] * 2.4, b[-1] * 2.4, b[0] * 2.4), interpolation="bilinear")
    big = 1.8 if clean else 1.0   # site cards are shown small, so draw marks heavier
    ax.contour(A * 2.4, Bv * 2.4, one_per_winding, levels=[0.0], colors=["#4fb3ff"], linewidths=0.9 * big, alpha=0.9)
    ax.plot([0, aq * 2.4], [0, bq * 2.4], color="#e3323a", lw=1.4 * big, alpha=0.95)
    for (x, y, lab) in ((0, 0, "P"), (aq * 2.4, bq * 2.4, "Q")):
        ax.plot([x], [y], "o", ms=6 * big, mfc="none", mec="#ffd34d", mew=1.6 * big)
        ax.annotate(lab, (x, y), xytext=(6 * big, 6 * big), textcoords="offset points", color="#ffd34d", fontsize=9 * big, weight="bold")
    if clean:
        # no title or axes (the page captions the card); a 100 um scale bar instead
        ax.set_axis_off()
        x1 = a[-1] * 2.4 - 24
        y1 = b[-1] * 2.4 + 24
        ax.plot([x1 - 100, x1], [y1, y1], color="#e8e6e3", lw=3.5, solid_capstyle="butt")
        ax.text(x1 - 50, y1 + 10, "100 \u00b5m", color="#e8e6e3", fontsize=14, ha="center", va="bottom")
        fig.savefig(out, facecolor=fig.get_facecolor())
        plt.close(fig)
        return
    ax.set_xlabel("across the layers (um)", color="#9aa0a6", fontsize=8)
    ax.set_ylabel("along the scroll axis (um)", color="#9aa0a6", fontsize=8)
    ax.tick_params(colors="#9aa0a6", labelsize=7)
    for sp in ax.spines.values():
        sp.set_color("#3a3d42")
    who = "text line" if pair["source"] == "ours" else "human label"
    verdict = "agrees" if agree else "disagrees"
    est_s = "no estimate" if est is None else f"{est:.2f}"
    ax.set_title(f"{pair.get('segment', '')} {pair.get('collection', '')}\n{who}: {claim} winding{'s' if claim != 1 else ''} apart\n"
                 f"lasagna phase: {est_s} windings ({verdict})", color="#e8e6e3", fontsize=8.5, loc="left")
    fig.savefig(out, facecolor=fig.get_facecolor())
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("check_json")
    ap.add_argument("--source", default="ours", choices=["ours", "human"])
    ap.add_argument("--variant", default="vote5_cross_h08")
    ap.add_argument("--which", default="disagree", choices=["disagree", "agree", "all"])
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--group", default=None, help="name for the card files and index (default SOURCE-WHICH)")
    ap.add_argument("--clean", action="store_true", help="image only: no title or axes, with a scale bar (for the site)")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    group = args.group or f"{args.source}-{args.which}"

    d = json.load(open(args.check_json))
    rows = [p for p in d["pairs"] if p["source"] == args.source and p.get(args.variant) is not None]
    if args.which != "all":
        want = args.which == "agree"
        rows = [p for p in rows if (round(p[args.variant]) == p["k"]) == want]
    rng = np.random.default_rng(args.seed)
    if len(rows) > args.limit:
        rows = [rows[i] for i in sorted(rng.choice(len(rows), args.limit, replace=False))]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    raw = RemoteZarr(RAW_CT, level=1, level_scale=2, mem_chunks=160)
    cos = RemoteZarr(LASAGNA_COS, level=3, level_scale=8)
    index = []
    for i, p in enumerate(rows):
        name = f"{group}-{i:03d}.png"
        render(p, args.variant, raw, cos, out / name, clean=args.clean)
        index.append({"file": name, **{k: p.get(k) for k in ("source", "segment", "collection", "k", args.variant, "length_um", "radius_um")}})
        print(f"  {name}  {p.get('segment', '')} {p.get('collection', '')} k={p['k']} est={p.get(args.variant)}", flush=True)
    json.dump({"variant": args.variant, "cards": index}, open(out / f"{group}.json", "w"), indent=1)
    print(f"{len(index)} cards in {out} ({raw.fetched_bytes / 1e6:.0f} MB of raw CT downloaded)")


if __name__ == "__main__":
    main()
