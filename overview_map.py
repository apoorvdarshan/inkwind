"""Overview of one unrolled stretch: ink, mesh holes, our lines, X-ray check points.

  uv run python overview_map.py 20260623143441-w038-045 --out OUT.jpg [--reduce 4]

Mesh holes (invalid tifxyz cells) are tinted blue, invalid cells we bridge on a
continuous surface amber, our text lines are red, and
lasagna check points from lasagna-check.json / lasagna-twins.json are dots at
their start point: green where the lasagna count matches the claim, magenta
where it does not.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import tifffile
from PIL import Image, ImageDraw

from export_pcl import bridge_row_gaps

Image.MAX_IMAGE_PIXELS = None
HOME = Path.home() / "vesuvius"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("segment")
    ap.add_argument("--gen", default="gen0623")
    ap.add_argument("--reduce", type=int, default=4, help="ds8 pixels per output pixel")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    D = HOME / "data" / "PHercParis4" / args.gen / args.segment
    W = HOME / "work" / args.gen
    ink = Image.open(D / "ink-2.4um-ds8.jpg").convert("L")
    w, h = ink.size
    R = args.reduce
    base = ink.resize((w // R, h // R), Image.LANCZOS)
    rgb = Image.merge("RGB", [base, base, base])

    # mesh holes: one mesh cell = 20 full-res px = 2.5 ds8 px
    x, y, z = (tifffile.imread(D / "mesh-2.4um" / f"{a}.tif").astype(np.float64) for a in "xyz")
    valid = (x != -1) & np.isfinite(x)
    raw_invalid = ~valid.copy()
    bridge_row_gaps(np.stack([x, y, z], -1), valid)
    for mask, colour in ((~valid, (40, 90, 200)), (raw_invalid & valid, (230, 160, 40))):
        m = Image.fromarray((mask * 255).astype(np.uint8)).resize(base.size, Image.NEAREST)
        rgb = Image.composite(Image.blend(rgb, Image.new("RGB", base.size, colour), 0.55), rgb, m)

    d = ImageDraw.Draw(rgb)
    tr = json.load(open(W / f"{args.segment}-tracks.json"))
    k = tr["ds"] / R      # track coords are in ds8/ds pixels... tracks use the work image (ds8 / ds)
    for t in tr["tracks"]:
        pts = list(zip(np.asarray(t["u"]) * k, np.asarray(t["v"]) * k))
        if len(pts) > 1:
            d.line(pts[:: max(1, len(pts) // 400)], fill=(227, 50, 58), width=2)

    # check points, placed by their mesh (row, col) -> ds8 px = col * 2.5
    rc = json.load(open(W / f"{args.segment}-inkwind-mesh_rc.json"))["collections"]
    n_ok = n_bad = 0
    for path in (W / "lasagna-twins.json",):
        if not path.exists():
            continue
        tw = json.load(open(path))
        v = tw["variant"]
        for g in ("line", "row_twin", "random_twin"):
            for r in tw["groups"][g]:
                if r.get("segment") != args.segment or r.get(v) is None:
                    continue
                if "rc" in r:
                    row, col = r["rc"]
                else:
                    continue
                ok = round(r[v]) == r["k"]
                n_ok += ok
                n_bad += not ok
                cx, cy = col * 2.5 / R, row * 2.5 / R
                col_ = (80, 220, 120) if ok else (255, 60, 220)
                d.ellipse([cx - 5, cy - 5, cx + 5, cy + 5], outline=col_, width=2)
    rgb.save(args.out, quality=88)
    print(f"{args.out}: {rgb.size}, check points agree {n_ok}, disagree {n_bad}")


if __name__ == "__main__":
    main()
