"""Move text-line points from the fitted surface onto the inked papyrus.

Each point of a line sits on the fitted surface. ink_depth.py measured, on a
grid over that surface, how far along the normal the 3D ink peaks. A point is
moved along its normal by the median depth of the strong-ink grid points
within --radius cells of it, so it lands on the layer that carries the
writing. Points with too little ink nearby stay where they are and are
counted as unsnapped.

Writes <segment>-inkwind-snapped-same_windings.json (same collections, same
point ids, UUIDs derived with a "snapped:" prefix) and a -snap.json summary.

  uv run python snap_lines.py 20260623141924-w010-027 --gen gen0623
"""

from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path

import numpy as np
import tifffile

from ctlib import Umbilicus
from export_pcl import INKWIND_NS, bilinear, bridge_row_gaps
from ink_depth import mesh_normals

HOME = Path.home() / "vesuvius"
SPIRAL = HOME / "data" / "PHercParis4" / "spiral"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("segment")
    ap.add_argument("--gen", default="gen0623")
    ap.add_argument("--radius", type=int, default=12, help="neighbourhood half-size in mesh cells (12 = 0.58 mm)")
    ap.add_argument("--min-strength", type=float, default=None, help="ink value that counts as ink (default: the peak threshold of ink_depth.py)")
    ap.add_argument("--max-offset-um", type=float, default=60.0, help="ignore ink peaks farther than this from the surface")
    ap.add_argument("--min-samples", type=int, default=3)
    args = ap.parse_args()

    D = HOME / "data" / "PHercParis4" / args.gen / args.segment
    W = HOME / "work" / args.gen
    dm = np.load(W / f"{args.segment}-ink_depth.npz")
    # the ink peak nearest the surface, not the strongest: the strongest can be a neighbouring sheet's
    depth, strength, step = dm["near"], dm["near_val"], int(dm["step"])
    thr = args.min_strength if args.min_strength is not None else float(dm["peak"])

    umb = Umbilicus(SPIRAL / "umbilicus.json")
    x, y, z = (tifffile.imread(D / "mesh-2.4um" / f"{a}.tif").astype(np.float64) for a in "xyz")
    valid = (x != -1) & np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
    xyz = np.stack([x, y, z], -1)
    bridge_row_gaps(xyz, valid)
    normals = mesh_normals(xyz, valid, umb)

    pcl = json.load(open(W / f"{args.segment}-inkwind-same_windings.json"))
    rc = json.load(open(W / f"{args.segment}-inkwind-mesh_rc.json"))["collections"]
    good = strength >= thr
    k = max(1, args.radius // step)
    moved, kept, offsets, spreads = 0, 0, [], []
    for cid, c in pcl["collections"].items():
        ids = sorted(c["points"], key=int)
        RC = np.array(rc[cid], float)
        for pid, (r, col) in zip(ids, RC):
            gr, gc = int(round(r / step)), int(round(col / step))
            win_d = depth[max(0, gr - k):gr + k + 1, max(0, gc - k):gc + k + 1]
            win_g = good[max(0, gr - k):gr + k + 1, max(0, gc - k):gc + k + 1]
            d = win_d[win_g & np.isfinite(win_d)]
            d = d[np.abs(d) <= args.max_offset_um]
            if len(d) < args.min_samples:
                kept += 1
                continue
            dhat = float(np.median(d))
            n, ok = bilinear(normals, valid, np.array([r]), np.array([col]))
            if not ok[0]:
                kept += 1
                continue
            n = n[0] / (np.linalg.norm(n[0]) + 1e-12)
            p = np.array(c["points"][pid]["p"], float) * 4.0          # L0 x y z
            p = p + (dhat / 2.4) * n
            c["points"][pid]["p"] = [round(float(v) / 4.0, 3) for v in p]
            moved += 1
            offsets.append(dhat)
            spreads.append(float(np.median(np.abs(d - dhat))))
        c["uuid"] = str(uuid.uuid5(INKWIND_NS, f"snapped:{args.segment}:{c['name']}"))
        c.setdefault("metadata", {})["snapped_to_3d_ink"] = True
    out = W / f"{args.segment}-inkwind-snapped-same_windings.json"
    json.dump(pcl, open(out, "w"))
    off = np.array(offsets)
    summary = {"segment": args.segment, "moved": moved, "unsnapped": kept, "ink_threshold": round(thr, 1),
               "offset_um": {"median": round(float(np.median(off)), 1), "p10": round(float(np.percentile(off, 10)), 1),
                             "p90": round(float(np.percentile(off, 90)), 1),
                             "abs_median": round(float(np.median(np.abs(off))), 1)} if len(off) else None,
               "local_spread_um_median": round(float(np.median(spreads)), 1) if spreads else None}
    json.dump(summary, open(W / f"{args.segment}-snap.json", "w"), indent=1)
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
