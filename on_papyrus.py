"""Share of a point collection's points that sit on papyrus, by lasagna.

Lasagna's cos field peaks inside the papyrus layers and dips between them.
A point whose cos is >= 0.5 is on a layer; below that it is in the gap between
two layers. Lasagna is a CT-only model, separate from the 3D ink model that
snap_lines.py uses, so this is an independent check of where points sit.

  uv run python on_papyrus.py A.json [B.json ...]
"""

from __future__ import annotations

import argparse
import json

import numpy as np

from ctlib import LASAGNA_COS, RemoteZarr


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("pcl", nargs="+")
    args = ap.parse_args()
    zr = RemoteZarr(LASAGNA_COS, level=3, level_scale=8)
    for path in args.pcl:
        d = json.load(open(path))
        P = np.array([p["p"] for c in d["collections"].values() for p in c["points"].values()], float)
        zyx = P[:, [2, 1, 0]] * 4.0
        cos = zr.gather(zyx).astype(np.float32) / 255.0      # nearest 19.2 um voxel
        print(f"{path.split('/')[-1]}: {len(P)} points, on papyrus (cos >= 0.5) {100 * np.mean(cos >= 0.5):.1f}%, "
              f"in a gap (cos < 0.3) {100 * np.mean(cos < 0.3):.1f}%, median cos {np.median(cos):.2f}")


if __name__ == "__main__":
    main()
