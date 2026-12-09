"""Find places where an unrolled stretch passes through the same papyrus twice.

A papyrus spot belongs to one winding. If two parts of the fitted surface that
are far apart along the surface (different windings) come within a few tens
of microns of each other in 3D, the fit has put two windings on the same
sheet: one of them is on the wrong sheet there. The rendered ink then shows
the same letters twice, which is what makes these easy to verify by eye.

For one segment:
  1. mesh vertices (2.4 um tifxyz, bridged) in a KD-tree; vertex pairs closer
     than --radius-um in 3D but more than --min-grid cells apart on the grid
  2. pairs grouped into clusters (connected on the grid)
  3. each cluster checked in the ink render: normalized cross-correlation of
     the two ink patches (small shifts allowed); high correlation = the same
     letters twice

  uv run python find_overlaps.py 20260623143441-w038-045 --gen gen0623 --out WORK/<seg>-overlaps.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import tifffile
from PIL import Image
from scipy.ndimage import label
from scipy.spatial import cKDTree

from export_pcl import bridge_row_gaps

Image.MAX_IMAGE_PIXELS = None
HOME = Path.home() / "vesuvius"
CELL_DS8 = 2.5        # one mesh cell = 20 full-res px = 2.5 ds8 px


def ncc_best(a: np.ndarray, b: np.ndarray, shift: int) -> tuple[float, tuple[int, int]]:
    """Best normalized cross-correlation of b against a over integer shifts."""
    h, w = a.shape
    best, arg = -1.0, (0, 0)
    for dy in range(-shift, shift + 1):
        for dx in range(-shift, shift + 1):
            ya, yb = max(0, dy), max(0, -dy)
            xa, xb = max(0, dx), max(0, -dx)
            aa = a[ya:h - yb, xa:w - xb]
            bb = b[yb:h - ya, xb:w - xa]
            if aa.size < 0.5 * a.size:
                continue
            aa = aa - aa.mean()
            bb = bb - bb.mean()
            den = np.sqrt((aa * aa).sum() * (bb * bb).sum())
            if den <= 1e-6:
                continue
            c = float((aa * bb).sum() / den)
            if c > best:
                best, arg = c, (dy, dx)
    return best, arg


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("segment")
    ap.add_argument("--gen", default="gen0623")
    ap.add_argument("--radius-um", type=float, default=30.0, help="3D distance that counts as the same spot")
    ap.add_argument("--min-grid", type=int, default=40, help="grid cells apart (along the surface) to count as different windings")
    ap.add_argument("--stride", type=int, default=1, help="use every n-th row and column")
    ap.add_argument("--patch", type=int, default=96, help="ink patch size for the correlation check (ds8 px)")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    D = HOME / "data" / "PHercParis4" / args.gen / args.segment
    x, y, z = (tifffile.imread(D / "mesh-2.4um" / f"{a}.tif").astype(np.float64) for a in "xyz")
    valid = (x != -1) & np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
    xyz = np.stack([x, y, z], -1)
    bridge_row_gaps(xyz, valid)
    s = args.stride
    sub_valid = valid[::s, ::s]
    rr, cc = np.nonzero(sub_valid)
    pts = xyz[::s, ::s][rr, cc].astype(np.float32)
    rr, cc = rr * s, cc * s
    r_vox = args.radius_um / 2.4
    tree = cKDTree(pts)
    pairs = tree.query_pairs(r_vox, output_type="ndarray")
    if len(pairs):
        gd = np.maximum(np.abs(rr[pairs[:, 0]] - rr[pairs[:, 1]]), np.abs(cc[pairs[:, 0]] - cc[pairs[:, 1]]))
        pairs = pairs[gd > args.min_grid]
    print(f"{args.segment}: {len(pts)} vertices, {len(pairs)} vertex pairs within {args.radius_um:g} um "
          f"that are more than {args.min_grid} cells apart on the surface")

    clusters = []
    if len(pairs):
        # mark both sides on the grid and cluster each side's cells; a cluster pairs the
        # component of side A with the component its partners fall into
        a_mask = np.zeros(sub_valid.shape, bool)
        i, j = pairs[:, 0], pairs[:, 1]
        # orient pairs so side A is the smaller column (earlier along the spiral)
        swap = cc[i] > cc[j]
        i, j = np.where(swap, j, i), np.where(swap, i, j)
        a_mask[rr[i] // s, cc[i] // s] = True     # cluster on the sampled grid
        lab, n = label(a_mask, structure=np.ones((3, 3)))
        ink = np.asarray(Image.open(D / "ink-2.4um-ds8.jpg").convert("L"), np.float32) / 255.0
        H, W = ink.shape
        for k in range(1, n + 1):
            sel = lab[rr[i] // s, cc[i] // s] == k
            if sel.sum() < 3:
                continue
            ra, ca = rr[i][sel], cc[i][sel]
            rb, cb = rr[j][sel], cc[j][sel]
            dist = np.linalg.norm(pts[i[sel]] - pts[j[sel]], axis=1) * 2.4
            # representative: the pair nearest the middle of side A
            m = int(np.argmin((ra - ra.mean()) ** 2 + (ca - ca.mean()) ** 2))
            ya, xa = ra[m] * CELL_DS8, ca[m] * CELL_DS8
            yb, xb = rb[m] * CELL_DS8, cb[m] * CELL_DS8
            hp = args.patch // 2
            ok = all(hp <= v <= lim - hp for v, lim in ((ya, H), (yb, H), (xa, W), (xb, W)))
            corr, shift = (None, None)
            if ok:
                pa = ink[int(ya) - hp:int(ya) + hp, int(xa) - hp:int(xa) + hp]
                pb = ink[int(yb) - hp:int(yb) + hp, int(xb) - hp:int(xb) + hp]
                # a control: the same patch against a spot shifted along the row by a quarter turn
                corr, shift = ncc_best(pa, pb, 6)
            clusters.append({
                "cells": int(sel.sum() * s * s),
                "area_mm2": round(float(sel.sum() * (s * 0.048) ** 2), 3),
                "side_a_rc": [int(ra.min()), int(ca.min()), int(ra.max()), int(ca.max())],
                "side_b_rc": [int(rb.min()), int(cb.min()), int(rb.max()), int(cb.max())],
                "grid_cols_apart": int(np.median(np.abs(cb - ca))),
                "median_gap_um": round(float(np.median(dist)), 1),
                "rep_a_ds8": [round(float(xa), 1), round(float(ya), 1)],
                "rep_b_ds8": [round(float(xb), 1), round(float(yb), 1)],
                "rep_zyx_l0": [round(float(v), 1) for v in pts[i[sel]][m][[2, 1, 0]]],
                "ink_ncc": None if corr is None else round(corr, 3),
                "ink_shift_px": shift,
            })
    clusters.sort(key=lambda c: -c["cells"])
    for c in clusters[:15]:
        print(f"  {c['area_mm2']:7.3f} mm2  cols apart {c['grid_cols_apart']:5d}  gap {c['median_gap_um']:5.1f} um  "
              f"ink NCC {c['ink_ncc']}  A{c['rep_a_ds8']} B{c['rep_b_ds8']}")
    json.dump({"segment": args.segment, "gen": args.gen, "radius_um": args.radius_um, "min_grid": args.min_grid,
               "stride": s, "vertex_pairs": int(len(pairs)), "clusters": clusters}, open(args.out, "w"), indent=1)
    print(f"{len(clusters)} clusters -> {args.out}")


if __name__ == "__main__":
    main()
