"""One row per exported text line, for filtering the constraints.

For every collection in <seg>-inkwind-same_windings.json of a generation:
uuid, name, points, length in 3D, turns spanned around the umbilicus, the
line's text strength (mean prominence from the tracer), the share of its
points within --edge cells of a mesh hole or border (where a traced line can
be edge noise), and its X-ray (lasagna) check where it spans a full turn:
pairs checked and pairs that agree.

  uv run python line_table.py --gen gen0701      -> WORK/<gen>/<seg>-inkwind-lines.json and lines-summary.json
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import tifffile
from scipy.ndimage import distance_transform_edt

from ctlib import Umbilicus
from export_pcl import bridge_row_gaps

HOME = Path.home() / "vesuvius"
SPIRAL = HOME / "data" / "PHercParis4" / "spiral"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gen", default="gen0701")
    ap.add_argument("--edge", type=int, default=12, help="cells from a mesh hole or border that count as near the edge")
    args = ap.parse_args()
    D = HOME / "data" / "PHercParis4" / args.gen
    W = HOME / "work" / args.gen
    umb = Umbilicus(SPIRAL / "umbilicus.json")
    check = W / "lasagna-check.json"
    xr = defaultdict(lambda: [0, 0])
    variant = None
    if check.exists():
        d = json.load(open(check))
        rep = W / "lasagna-report.json"
        variant = json.load(open(rep))["variant"] if rep.exists() else "vote5_hilbert"
        for p in d["pairs"]:
            if p["source"] == "ours" and p.get(variant) is not None:
                xr[(p["segment"], p["collection"])][0] += 1
                xr[(p["segment"], p["collection"])][1] += int(round(p[variant]) == p["k"])
    totals = defaultdict(float)
    for seg in (D / "chunks.txt").read_text().split():
        pcl = W / f"{seg}-inkwind-same_windings.json"
        rcf = W / f"{seg}-inkwind-mesh_rc.json"
        if not pcl.exists() or not rcf.exists():
            continue
        x, y, z = (tifffile.imread(D / seg / "mesh-2.4um" / f"{a}.tif").astype(np.float64) for a in "xyz")
        valid = (x != -1) & np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
        bridge_row_gaps(np.stack([x, y, z], -1), valid)
        ed = distance_transform_edt(valid)
        doc = json.load(open(pcl))
        rc = json.load(open(rcf))["collections"]
        rows = []
        for cid, c in doc["collections"].items():
            ids = sorted(c["points"], key=int)
            P = np.array([c["points"][i]["p"] for i in ids], float)
            RC = np.rint(np.array(rc[cid], float)).astype(int)
            RC[:, 0] = np.clip(RC[:, 0], 0, ed.shape[0] - 1)
            RC[:, 1] = np.clip(RC[:, 1], 0, ed.shape[1] - 1)
            near_edge = float(np.mean(ed[RC[:, 0], RC[:, 1]] <= args.edge))
            th = np.unwrap(umb.theta(P))
            n, a = xr.get((seg, c["name"]), (0, 0))
            rows.append({"uuid": c.get("uuid"), "name": c["name"], "points": len(ids),
                         "length_mm": round(float(np.linalg.norm(np.diff(P, axis=0), axis=1).sum() * 9.6e-3), 2),
                         "turns": round(float(abs(th[-1] - th[0]) / (2 * np.pi)), 3),
                         "text_strength": c.get("metadata", {}).get("mean_prominence"),
                         "near_edge_share": round(near_edge, 3),
                         "xray_pairs": n, "xray_agree": a})
            totals["lines"] += 1
            totals["points"] += len(ids)
            totals["near_edge_points"] += near_edge * len(ids)
            totals["lines_with_xray"] += n > 0
            totals["lines_all_agree"] += n > 0 and a == n
        json.dump({"segment": seg, "xray_variant": variant, "lines": rows}, open(W / f"{seg}-inkwind-lines.json", "w"), indent=1)
    summary = {k: int(v) for k, v in totals.items()}
    summary["near_edge_point_share"] = round(totals["near_edge_points"] / max(totals["points"], 1), 3)
    json.dump(summary, open(W / "lines-summary.json", "w"), indent=1)
    print(args.gen, summary)


if __name__ == "__main__":
    main()
