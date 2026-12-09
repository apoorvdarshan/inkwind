"""Does a new unrolling keep the text an older one could read?

For one stretch present in two generations A and B (same winding range), every
3D point of A's text lines is looked up on B's mesh: if B's surface passes
within --near-um of it, B still runs over the written sheet there ("kept");
otherwise B has moved its surface off that writing ("lost" in B). The same
is done the other way round ("gained" in B = B's text that A's surface misses).

Points are grouped into places (clusters on the source mesh grid) and each
place gets its location in both renders, so the two can be put side by side.

  uv run python compare_gens.py --a gen0623 --b gen0701 [--winds w010-027 ...] --out WORK/compare-0623-0701.json
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import numpy as np
import tifffile
from scipy.ndimage import distance_transform_edt, label
from scipy.spatial import cKDTree

from export_pcl import bridge_row_gaps

HOME = Path.home() / "vesuvius"
CELL_DS8 = 2.5


def segments(gen: str) -> dict[str, str]:
    lst = (HOME / "data" / "PHercParis4" / gen / "chunks.txt").read_text().split()
    return {re.search(r"(w\d{3}-\d{3})$", s).group(1): s for s in lst if re.search(r"w\d{3}-\d{3}$", s)}


def load_mesh(gen: str, seg: str, stride: int):
    D = HOME / "data" / "PHercParis4" / gen / seg / "mesh-2.4um"
    x, y, z = (tifffile.imread(D / f"{a}.tif").astype(np.float64) for a in "xyz")
    valid = (x != -1) & np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
    xyz = np.stack([x, y, z], -1)
    bridge_row_gaps(xyz, valid)
    n = np.cross(np.gradient(xyz, axis=1), np.gradient(xyz, axis=0))
    n /= np.linalg.norm(n, axis=-1, keepdims=True) + 1e-12
    rr, cc = np.nonzero(valid[::stride, ::stride])
    pts = xyz[::stride, ::stride][rr, cc]
    nrm = n[::stride, ::stride][rr, cc]
    return pts, nrm, rr * stride, cc * stride, valid.shape


def edge_distance(gen: str, seg: str) -> np.ndarray:
    """Cells from each grid cell to the nearest invalid cell of the mesh (after bridging)."""
    D = HOME / "data" / "PHercParis4" / gen / seg / "mesh-2.4um"
    x, y, z = (tifffile.imread(D / f"{a}.tif").astype(np.float64) for a in "xyz")
    valid = (x != -1) & np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
    bridge_row_gaps(np.stack([x, y, z], -1), valid)
    return distance_transform_edt(valid)


def text_points(gen: str, seg: str):
    W = HOME / "work" / gen
    pcl = W / f"{seg}-inkwind-same_windings.json"
    rcf = W / f"{seg}-inkwind-mesh_rc.json"
    if not pcl.exists() or not rcf.exists():
        return None, None
    d = json.load(open(pcl))
    rc = json.load(open(rcf))["collections"]
    P, RC = [], []
    for cid, c in d["collections"].items():
        ids = sorted(c["points"], key=int)
        P += [c["points"][i]["p"] for i in ids]
        RC += rc[cid]
    return np.array(P, float) * 4.0, np.array(RC, float)     # L0 xyz, (row, col)


args_cover_um = 500.0


def one_way(src_gen, src_seg, dst_gen, dst_seg, near_um, stride, edge_cells=12):
    P, RC = text_points(src_gen, src_seg)
    if P is None or not len(P):
        return None
    # text traced right at a mesh edge is often edge noise, not writing: leave it out
    ed = edge_distance(src_gen, src_seg)
    r_i = np.clip(np.rint(RC[:, 0]).astype(int), 0, ed.shape[0] - 1)
    c_i = np.clip(np.rint(RC[:, 1]).astype(int), 0, ed.shape[1] - 1)
    inner = ed[r_i, c_i] > edge_cells
    n_edge = int((~inner).sum())
    P, RC = P[inner], RC[inner]
    pts, nrm, rr, cc, shape = load_mesh(dst_gen, dst_seg, stride)
    tree = cKDTree(pts)
    dist, idx = tree.query(P)
    # offset from the surface along its normal; vertices are 48 um apart, so the
    # plain distance to the nearest vertex overstates it for a point on the surface
    perp = np.abs(np.einsum("ij,ij->i", P - pts[idx], nrm[idx]))
    dist_um = np.where(dist * 2.4 <= 0.75 * stride * 20 * 2.4 + near_um, perp, dist) * 2.4
    covered = dist * 2.4 <= args_cover_um          # the other stretch reaches this spot at all
    kept = covered & (dist_um <= near_um)
    # cluster the moved points (covered, not kept) on the source grid (40-cell bins: a line's points are ~35 cells apart)
    miss = covered & ~kept
    places = []
    if miss.any():
        bins = (RC[miss] // 40).astype(int)
        grid = np.zeros((bins[:, 0].max() + 2, bins[:, 1].max() + 2), bool)
        grid[bins[:, 0], bins[:, 1]] = True
        lab, n = label(grid, structure=np.ones((3, 3)))
        ids = lab[bins[:, 0], bins[:, 1]]
        mi = np.flatnonzero(miss)
        for k in range(1, n + 1):
            sel = mi[ids == k]
            if len(sel) < 3:
                continue
            j = sel[np.argmin(np.abs(dist_um[sel] - np.median(dist_um[sel])))]
            places.append({"points": int(len(sel)), "median_dist_um": round(float(np.median(dist_um[sel])), 1),
                           "src_ds8": [round(float(RC[j, 1] * CELL_DS8), 1), round(float(RC[j, 0] * CELL_DS8), 1)],
                           "dst_ds8": [round(float(cc[idx[j]] * CELL_DS8), 1), round(float(rr[idx[j]] * CELL_DS8), 1)],
                           "zyx_l0": [round(float(v), 1) for v in P[j][[2, 1, 0]]]})
    places.sort(key=lambda p: -p["points"])
    cv = dist_um[covered]
    return {"points": int(len(P)), "near_edge_skipped": n_edge, "covered": int(covered.sum()), "outside": int((~covered).sum()),
            "kept": int(kept.sum()), "moved": int((covered & ~kept).sum()),
            "kept_pct": round(100 * float(kept.sum() / max(covered.sum(), 1)), 2),
            "offset_um_p50": round(float(np.median(cv)), 1) if len(cv) else None,
            "offset_um_p90": round(float(np.percentile(cv, 90)), 1) if len(cv) else None,
            "places": places}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", default="gen0623")
    ap.add_argument("--b", default="gen0701")
    ap.add_argument("--winds", nargs="*", default=None, help="winding ranges to compare, e.g. w010-027 (default: all shared)")
    ap.add_argument("--near-um", type=float, default=50.0,
                    help="surfaces this close count as the same sheet (renders of both show the same letters)")
    ap.add_argument("--stride", type=int, default=1)
    ap.add_argument("--cover-um", type=float, default=500.0, help="farther than this from every vertex = outside the other stretch")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    global args_cover_um
    args_cover_um = args.cover_um
    A, B = segments(args.a), segments(args.b)
    winds = args.winds or sorted(set(A) & set(B), key=lambda w: int(w[1:4]))
    res = {"a": args.a, "b": args.b, "near_um": args.near_um, "stretches": {}}
    for w in winds:
        if w not in A or w not in B:
            continue
        ab = one_way(args.a, A[w], args.b, B[w], args.near_um, args.stride)
        ba = one_way(args.b, B[w], args.a, A[w], args.near_um, args.stride)
        res["stretches"][w] = {"a_segment": A[w], "b_segment": B[w], "a_text_on_b": ab, "b_text_on_a": ba}
        fmt = lambda r: "no text" if r is None else (f"kept {r['kept_pct']:5.1f}% of {r['covered']:5d} covered (offset p50 {r['offset_um_p50']} um), "
                                                     f"moved {r['moved']} in {len(r['places'])} places, outside {r['outside']}")
        print(f"{w}: {args.a} text on {args.b} surface {fmt(ab)} | {args.b} text on {args.a} surface {fmt(ba)}", flush=True)
    json.dump(res, open(args.out, "w"), indent=1)
    print("wrote", args.out)


if __name__ == "__main__":
    main()
