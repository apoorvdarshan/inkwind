"""Figures for REPORT.md, written to docs/figures/ (reproducible from the work outputs).

  uv run python make_figures.py
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import tifffile  # noqa: E402
from PIL import Image, ImageDraw, ImageOps  # noqa: E402

Image.MAX_IMAGE_PIXELS = None
HOME = Path.home() / "vesuvius"
OUT = Path(__file__).resolve().parent / "docs" / "figures"
GENS = [("gen0623", "23 June 2026"), ("gen0701", "1 July 2026")]
INK = "#e3323a"


def seg_of(gen: str, wind: str) -> str:
    return next(s for s in (HOME / "data" / "PHercParis4" / gen / "chunks.txt").read_text().split() if s.endswith(wind))


def traced_lines(gen="gen0623", wind="w038-045", box=(5400, 300, 8400, 1900), width=1600):
    """A crop of an ink render with our traced lines drawn on it."""
    seg = seg_of(gen, wind)
    ink = Image.open(HOME / "data" / "PHercParis4" / gen / seg / "ink-2.4um-ds8.jpg").convert("L")
    crop = ImageOps.autocontrast(ink.crop(box)).convert("RGB")
    k = width / crop.width
    crop = crop.resize((width, round(crop.height * k)), Image.LANCZOS)
    d = ImageDraw.Draw(crop)
    tr = json.load(open(HOME / "work" / gen / f"{seg}-tracks.json"))
    for t in tr["tracks"]:
        u = (np.asarray(t["u"], float) * tr["ds"] - box[0]) * k
        v = (np.asarray(t["v"], float) * tr["ds"] - box[1]) * k
        keep = (u >= 0) & (u < crop.width) & (v >= 0) & (v < crop.height)
        if keep.sum() > 2:
            d.line(list(zip(u[keep], v[keep])), fill=(227, 50, 58), width=3)
    crop.save(OUT / "traced-lines.jpg", quality=84)


def xray_chart():
    """X-ray (lasagna) agreement: human pairs, the fit's own claims, our lines; per generation."""
    rows = []
    for gen, label in GENS:
        rep = HOME / "work" / gen / "lasagna-report.json"
        tw = HOME / "work" / gen / "lasagna-twins.json"
        if not rep.exists() or not tw.exists():
            continue
        r = json.load(open(rep))
        t = json.load(open(tw))
        v = t["variant"]

        def pct(g):
            m = [x for x in t["groups"][g] if x.get(v) is not None]
            return 100 * np.mean([round(x[v]) == x["k"] for x in m]), len(m)
        h = 100 * r["human"]["agree"] / r["human"]["measured"], r["human"]["measured"]
        rows.append((label, [("Pairs labelled by people", h), ("Unrolling's own claims, random places", pct("random_twin")),
                             ("Unrolling's own claims, from our points", pct("row_twin")), ("Pairs on our text lines", pct("line"))]))
    if not rows:
        return
    fig, axes = plt.subplots(1, len(rows), figsize=(6.2 * len(rows), 3.4), dpi=150, sharey=True)
    axes = np.atleast_1d(axes)
    colours = ["#3c474e", "#5b8def", "#8fb0f3", INK]
    for ax, (label, items) in zip(axes, rows):
        names = [n for n, _ in items]
        vals = [p for _, (p, n) in items]
        ax.barh(range(len(items))[::-1], vals, color=colours)
        for i, (_, (p, n)) in enumerate(items):
            ax.text(p + 0.5, len(items) - 1 - i, f"{p:.1f}% of {n:,}", va="center", fontsize=8.5)
        ax.set_yticks(range(len(items))[::-1], names, fontsize=8.5)
        ax.set_xlim(50, 105)
        ax.set_title(f"Unrolling of {label}", fontsize=10, loc="left")
        ax.set_xlabel("X-ray model agrees with the turn count (%)", fontsize=8.5)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    fig.tight_layout()
    fig.savefig(OUT / "xray-check.png")
    plt.close(fig)


def stripes(gen="gen0623", wind="w038-045", box=(11500, 600, 13700, 1800), width=1400):
    """Mesh stripes: invalid columns on a continuous surface (amber = bridged)."""
    from export_pcl import bridge_row_gaps
    seg = seg_of(gen, wind)
    D = HOME / "data" / "PHercParis4" / gen / seg
    x, y, z = (tifffile.imread(D / "mesh-2.4um" / f"{a}.tif").astype(np.float64) for a in "xyz")
    valid = (x != -1) & np.isfinite(x)
    raw_invalid = ~valid.copy()
    bridge_row_gaps(np.stack([x, y, z], -1), valid)
    ink = Image.open(D / "ink-2.4um-ds8.jpg").convert("L").crop(box)
    k = width / ink.width
    base = Image.merge("RGB", [ImageOps.autocontrast(ink)] * 3).resize((width, round(ink.height * k)), Image.LANCZOS)
    r0, c0, r1, c1 = (int(box[1] / 2.5), int(box[0] / 2.5), int(box[3] / 2.5), int(box[2] / 2.5))
    for mask, colour in ((raw_invalid[r0:r1, c0:c1] & valid[r0:r1, c0:c1], (240, 170, 40)), (~valid[r0:r1, c0:c1], (40, 90, 200))):
        m = Image.fromarray((mask * 255).astype(np.uint8)).resize(base.size, Image.NEAREST)
        base = Image.composite(Image.blend(base, Image.new("RGB", base.size, colour), 0.5), base, m)
    base.save(OUT / "mesh-stripes.jpg", quality=84)


def pinch_chart():
    """Area where two windings of the fitted surface come within 30 um, per stretch and generation."""
    import re
    fig, ax = plt.subplots(figsize=(10, 3.2), dpi=150)
    width = 0.4
    per_gen = {}
    for gen, _ in GENS:
        rows = {}
        for f in (HOME / "work" / gen).glob("*-overlaps.json"):
            d = json.load(open(f))
            m = re.search(r"w(\d{3})-(\d{3})$", d["segment"])
            rows[(int(m.group(1)), int(m.group(2)))] = sum(c["area_mm2"] for c in d["clusters"])
        per_gen[gen] = rows
    keys = sorted(set().union(*[set(r) for r in per_gen.values()]))
    for gi, ((gen, label), colour) in enumerate(zip(GENS, ("#8fb0f3", "#3c474e"))):
        rows = per_gen[gen]
        idx = [i for i, k in enumerate(keys) if k in rows]
        ax.bar(np.array(idx) + (gi - 0.5) * width, [max(rows[keys[i]], 0.1) for i in idx], width, color=colour,
               label=f"Unrolling of {label}")
    ticks = [f"{a}-{b}" for a, b in keys]
    ax.set_yscale("log")
    ax.set_xticks(np.arange(len(ticks)), ticks, rotation=90, fontsize=7)
    ax.set_xlabel("Turns (stretch)", fontsize=8.5)
    ax.set_ylabel("Pinched area (mm²)", fontsize=8.5)
    ax.set_title("Where two turns of the unrolled surface come within 30 µm of each other", fontsize=10, loc="left")
    ax.legend(fontsize=8, frameon=False)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    fig.tight_layout()
    fig.savefig(OUT / "pinches.png")
    plt.close(fig)


def copy_cards():
    """A few picture cards of the X-ray check (from site/data/<gen>/cards)."""
    site = Path(__file__).resolve().parent / "site" / "data"
    dst = OUT / "cards"
    dst.mkdir(parents=True, exist_ok=True)
    for gen, _ in GENS:
        for group in ("ours-agree", "ours-flagged", "ours-disagree"):
            idx = site / gen / "cards" / f"{group}.json"
            if not idx.exists():
                continue
            for c in json.load(open(idx))["cards"][:2]:
                im = Image.open(site / gen / "cards" / c["file"]).convert("RGB")
                im.thumbnail((720, 720))
                im.save(dst / f"{gen}-{c['file'].replace('.png', '.jpg')}", quality=84)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    traced_lines()
    xray_chart()
    stripes()
    pinch_chart()
    copy_cards()
    for p in sorted(OUT.rglob("*.*")):
        print(f"{p.relative_to(OUT)}  {p.stat().st_size / 1e3:.0f} KB")


if __name__ == "__main__":
    main()
