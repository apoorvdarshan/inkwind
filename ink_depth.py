"""Where is the ink, relative to the fitted surface? A depth map from 3D ink.

The ink render of a segment is made from a slab of CT around the fitted
surface, so text shows up even when the surface sits beside the inked papyrus
rather than on it. The Vesuvius Challenge's volumetric ink prediction locates
ink in 3D. Along the surface normal at each grid point we read it from
-range to +range and record where it peaks:

  depth     signed distance (um) from the fitted surface to the strongest
            ink in the window, positive = outward (away from the umbilicus)
  strength  that peak's ink value (0..255)
  near      signed distance to the ink peak nearest the surface: the closest
            local maximum of at least --peak (strongest ink can belong to a
            neighbouring sheet when this sheet is blank at that spot)
  near_val  that peak's ink value

Uses: snapping text-line points onto the inked surface (snap_lines.py), and
an error map: a fit that follows its sheet keeps the ink at a steady depth,
while a jump of about one winding spacing means the fit changed sheets.

  uv run python ink_depth.py 20260623141924-w010-027 --gen gen0623 --step 4
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import tifffile
from scipy.ndimage import gaussian_filter1d

from ctlib import INK_3D, RemoteZarr, Umbilicus
from export_pcl import bridge_row_gaps

HOME = Path.home() / "vesuvius"
SPIRAL = HOME / "data" / "PHercParis4" / "spiral"


def mesh_normals(xyz: np.ndarray, valid: np.ndarray, umb: Umbilicus) -> np.ndarray:
    """Unit normals (x, y, z) on the grid, oriented away from the umbilicus."""
    du = np.gradient(xyz, axis=1)
    dv = np.gradient(xyz, axis=0)
    n = np.cross(du, dv)
    n /= np.linalg.norm(n, axis=-1, keepdims=True) + 1e-12
    p = xyz / 4.0                                     # 9.6 um frame of the umbilicus
    cx = np.interp(p[..., 2], umb.z, umb.x)
    cy = np.interp(p[..., 2], umb.z, umb.y)
    out = (p[..., 0] - cx) * n[..., 0] + (p[..., 1] - cy) * n[..., 1]
    n[out < 0] *= -1
    n[~valid] = 0
    return n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("segment")
    ap.add_argument("--gen", default="gen0623")
    ap.add_argument("--level", type=int, default=2, help="3D ink pyramid level (2 = 9.6 um)")
    ap.add_argument("--step", type=int, default=4, help="grid step in mesh cells (4 = 192 um)")
    ap.add_argument("--range-um", type=float, default=100.0)
    ap.add_argument("--batch", type=int, default=20000, help="grid points per read batch")
    ap.add_argument("--peak", type=float, default=128.0, help="ink value a local maximum needs to count as ink")
    args = ap.parse_args()

    D = HOME / "data" / "PHercParis4" / args.gen / args.segment
    W = HOME / "work" / args.gen
    umb = Umbilicus(SPIRAL / "umbilicus.json")
    x, y, z = (tifffile.imread(D / "mesh-2.4um" / f"{a}.tif").astype(np.float64) for a in "xyz")
    valid = (x != -1) & np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
    xyz = np.stack([x, y, z], -1)
    bridge_row_gaps(xyz, valid)
    normals = mesh_normals(xyz, valid, umb)

    s = args.step
    gv = valid[::s, ::s]
    gp = xyz[::s, ::s]
    gn = normals[::s, ::s]
    rr, cc = np.nonzero(gv)
    t_um = np.arange(-args.range_um, args.range_um + 1e-9, 4.8)
    t_vox = t_um / 2.4
    zr = RemoteZarr(INK_3D, level=args.level, level_scale=2 ** args.level, mem_chunks=400)
    depth = np.full(gv.shape, np.nan, np.float32)
    strength = np.zeros(gv.shape, np.float32)
    near = np.full(gv.shape, np.nan, np.float32)
    near_val = np.zeros(gv.shape, np.float32)
    t0 = time.time()
    for a in range(0, len(rr), args.batch):
        r, c = rr[a:a + args.batch], cc[a:a + args.batch]
        P = gp[r, c][:, None, :] + t_vox[None, :, None] * gn[r, c][:, None, :]     # (n, k, xyz)
        vals = zr.gather(P[..., [2, 1, 0]].reshape(-1, 3)).reshape(len(r), len(t_vox)).astype(np.float32)
        vals = gaussian_filter1d(vals, 1.0, axis=1)
        k = np.argmax(vals, axis=1)
        depth[r, c] = t_um[k]
        strength[r, c] = vals[np.arange(len(r)), k]
        # local maxima of at least --peak, the one nearest t = 0
        pad = np.pad(vals, ((0, 0), (1, 1)), constant_values=-1)
        is_peak = (vals >= pad[:, :-2]) & (vals > pad[:, 2:]) & (vals >= args.peak)
        dist = np.where(is_peak, np.abs(t_um)[None, :], np.inf)
        kn = np.argmin(dist, axis=1)
        has = np.isfinite(dist[np.arange(len(r)), kn])
        near[r[has], c[has]] = t_um[kn[has]]
        near_val[r[has], c[has]] = vals[np.arange(len(r)), kn][has]
        if (a // args.batch) % 10 == 0:
            print(f"  {min(a + args.batch, len(rr))}/{len(rr)} grid points, {zr.fetched_bytes / 1e9:.2f} GB read, {time.time() - t0:.0f} s", flush=True)
    out = W / f"{args.segment}-ink_depth.npz"
    np.savez_compressed(out, depth=depth, strength=strength, near=near, near_val=near_val,
                        step=s, level=args.level, range_um=args.range_um, peak=args.peak)
    m = strength > 0
    nn = np.isfinite(near)
    print(f"{args.segment}: {int(gv.sum())} grid points; ink peak >= {args.peak:g} near {100 * nn.mean() / max(gv.mean(), 1e-9) * gv.mean():.1f}% "
          f"of grid; nearest-peak depth p10/p50/p90 {np.percentile(near[nn], 10):.0f}/{np.percentile(near[nn], 50):.0f}/"
          f"{np.percentile(near[nn], 90):.0f} um, within 30 um: {100 * np.mean(np.abs(near[nn]) <= 30):.0f}% -> {out}")


if __name__ == "__main__":
    main()
