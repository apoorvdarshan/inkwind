"""Picture of ink_depth.py output over the ink render.

Colour = where the 3D ink peaks relative to the fitted surface: white on the
surface, red outward, blue inward, saturating at --scale-um; grey where there
is no strong ink. Text-line points (red ticks) optional.

  uv run python depth_map.py 20260623141924-w010-027 --gen gen0623 --out OUT.jpg
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
HOME = Path.home() / "vesuvius"


def colourize(depth: np.ndarray, strength: np.ndarray, thr: float, scale: float) -> np.ndarray:
    d = np.clip(np.nan_to_num(depth) / scale, -1, 1)
    rgb = np.empty(depth.shape + (3,), np.float32)
    pos, neg = np.clip(d, 0, 1), np.clip(-d, 0, 1)
    rgb[..., 0] = 1 - neg * 0.85
    rgb[..., 1] = 1 - (pos + neg) * 0.8
    rgb[..., 2] = 1 - pos * 0.85
    weak = ~(strength >= thr) | ~np.isfinite(depth)
    rgb[weak] = 0.35
    return (rgb * 255).astype(np.uint8)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("segment")
    ap.add_argument("--gen", default="gen0623")
    ap.add_argument("--scale-um", type=float, default=100.0)
    ap.add_argument("--reduce", type=int, default=4, help="ds8 pixels per output pixel")
    ap.add_argument("--alpha", type=float, default=0.55)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    D = HOME / "data" / "PHercParis4" / args.gen / args.segment
    W = HOME / "work" / args.gen
    dm = np.load(W / f"{args.segment}-ink_depth.npz")
    depth, strength = (dm["near"], dm["near_val"]) if "near" in dm else (dm["depth"], dm["strength"])
    thr = float(dm["peak"]) if "peak" in dm else float(np.percentile(strength[strength > 0], 75))
    ink = Image.open(D / "ink-2.4um-ds8.jpg").convert("L")
    size = (ink.width // args.reduce, ink.height // args.reduce)
    base = Image.merge("RGB", [ink.resize(size, Image.LANCZOS)] * 3)
    over = Image.fromarray(colourize(depth, strength, thr, args.scale_um)).resize(size, Image.NEAREST)
    Image.blend(base, over, args.alpha).save(args.out, quality=86)
    m = strength >= thr
    print(f"{args.out}: {size}; strong-ink share {100 * m.mean():.1f}%, depth p10/p50/p90 "
          f"{np.nanpercentile(depth[m], 10):.0f}/{np.nanpercentile(depth[m], 50):.0f}/{np.nanpercentile(depth[m], 90):.0f} um")


if __name__ == "__main__":
    main()
