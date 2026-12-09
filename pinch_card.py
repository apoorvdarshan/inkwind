"""Picture of a pinch: two windings of a fitted surface on one papyrus layer.

A horizontal slice of the raw CT through the pinch, with the two windings of
the fitted surface drawn where they cross that slice (side A red, side B
blue). Elsewhere the two curves are one winding apart; at the pinch they meet.

  uv run python pinch_card.py 20260623143441-w038-045 --gen gen0623 --cluster 0 --out OUT.png
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import tifffile  # noqa: E402

from ctlib import RAW_CT, RemoteZarr  # noqa: E402
from export_pcl import bridge_row_gaps  # noqa: E402

HOME = Path.home() / "vesuvius"


def slice_curve(xyz, valid, rows, cols, z0):
    """Where the surface crosses z = z0: for each column, interpolate between the rows that straddle z0."""
    pts = []
    for c in range(cols[0], cols[1]):
        zc = xyz[rows[0]:rows[1], c, 2]
        vc = valid[rows[0]:rows[1], c]
        for r in range(len(zc) - 1):
            if vc[r] and vc[r + 1] and (zc[r] - z0) * (zc[r + 1] - z0) <= 0 and zc[r] != zc[r + 1]:
                t = (z0 - zc[r]) / (zc[r + 1] - zc[r])
                p = xyz[rows[0] + r, c] * (1 - t) + xyz[rows[0] + r + 1, c] * t
                pts.append(p[:2])
                break
        else:
            pts.append([np.nan, np.nan])
    return np.array(pts)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("segment")
    ap.add_argument("--gen", default="gen0623")
    ap.add_argument("--cluster", type=int, default=0)
    ap.add_argument("--half-mm", type=float, default=1.2)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    D = HOME / "data" / "PHercParis4" / args.gen / args.segment
    W = HOME / "work" / args.gen
    c = json.load(open(W / f"{args.segment}-overlaps.json"))["clusters"][args.cluster]
    x, y, z = (tifffile.imread(D / "mesh-2.4um" / f"{a}.tif").astype(np.float64) for a in "xyz")
    valid = (x != -1) & np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
    xyz = np.stack([x, y, z], -1)
    bridge_row_gaps(xyz, valid)
    z0, y0, x0 = c["rep_zyx_l0"]
    half = args.half_mm * 1000 / 2.4                       # level-0 voxels
    curves = []
    for side in ("a", "b"):
        r0, c0, r1, c1 = c[f"side_{side}_rc"]
        span = int(half / 20) + 10
        rows = (max(0, r0 - 60), min(x.shape[0], r1 + 60))
        cols = (max(0, (c0 + c1) // 2 - span), min(x.shape[1], (c0 + c1) // 2 + span))
        curves.append(slice_curve(xyz, valid, rows, cols, z0))
    raw = RemoteZarr(RAW_CT, level=1, level_scale=2, mem_chunks=120)
    n = int(2 * half / 2)                                  # 4.8 um pixels
    gx = np.linspace(x0 - half, x0 + half, n)
    gy = np.linspace(y0 - half, y0 + half, n)
    X, Y = np.meshgrid(gx, gy)
    img = raw.sample(np.stack([np.full(X.size, z0), Y.ravel(), X.ravel()], -1)).reshape(n, n)
    lo, hi = np.percentile(img[img > 0], [1, 99.5]) if np.any(img > 0) else (0, 255)
    ext = (-half * 2.4e-3, half * 2.4e-3, half * 2.4e-3, -half * 2.4e-3)
    fig = plt.figure(figsize=(6, 6), dpi=150)
    ax = fig.add_axes((0, 0, 1, 1))
    ax.imshow(img, cmap="gray", vmin=lo, vmax=hi, extent=ext)
    for curve, colour, label in zip(curves, ("#e3323a", "#4fb3ff"), ("turn A", "turn B")):
        ax.plot((curve[:, 0] - x0) * 2.4e-3, (curve[:, 1] - y0) * 2.4e-3, color=colour, lw=2.2, label=label)
    ax.plot([0], [0], "o", ms=14, mfc="none", mec="#ffd34d", mew=2.2)
    ax.set_xlim(ext[0], ext[1])
    ax.set_ylim(ext[2], ext[3])
    ax.set_axis_off()
    ax.plot([ext[1] - 0.35, ext[1] - 0.15], [ext[2] - 0.12] * 2, color="w", lw=3)
    ax.text(ext[1] - 0.25, ext[2] - 0.17, "200 µm", color="w", ha="center", fontsize=10)
    ax.legend(loc="upper left", fontsize=10, frameon=False, labelcolor="w")
    fig.savefig(args.out, facecolor="black")
    print(f"{args.out}: gap {c['median_gap_um']} um, area {c['area_mm2']} mm2, {c['grid_cols_apart']} columns apart")


if __name__ == "__main__":
    main()
