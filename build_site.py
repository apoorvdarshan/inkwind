"""Build the local progress site (~/vesuvius/site) from data and work outputs.

Writes web-sized images per section and data/status.json, which the page
polls. Images are only rebuilt when their source is newer.

  uv run python build_site.py                 # rebuild what changed
  uv run python build_site.py --log "text"    # also append a progress note
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

Image.MAX_IMAGE_PIXELS = None

HOME = Path.home() / "vesuvius"
DATA = HOME / "data" / "PHercParis4" / "gen0623"
WORK = HOME / "work" / "gen0623"
SITE = Path(__file__).resolve().parent / "site"
OUT = SITE / "data"
WEB_REDUCE = 3            # ds8 -> ds24 for the web
UM_PER_FULL_PX = 2.4      # full-resolution render pixel = 2.4 um on the papyrus
LINE_RGBA = (91, 141, 239, 235)

SCROLL = {
    "name": "PHerc. Paris. 4",
    "nickname": "Scroll 1",
    "turns": 130,
    "found": "Villa of the Papyri, Herculaneum",
    "buried": "79 AD, by the eruption of Mount Vesuvius",
    "scans": 6,
    "scan_note": "X-ray CT scans at different sharpness; the sharpest full scan has about 80 trillion 3D pixels",
    "human_marks": {"checked_patches": 27399, "unchecked_patches": 203900, "layer_points": 7645},
    "title_known": False,
    "source": "Vesuvius Challenge open data and scrollprize.org, read on 9 December 2026",
}

CHALLENGE = {
    "scanned": 45,
    "with_ink": 9,
    "fully_read": 1,
    "fully_read_name": "PHerc. 1667 (June 2026)",
    "titles_found": 2,
    "grand_prize_scrolls": 13,
    "grand_prize_deadline": "25 June 2027",
    "source": "scrollprize.org, read on 9 December 2026",
}


def newer(src: Path, dst: Path) -> bool:
    return src.exists() and (not dst.exists() or src.stat().st_mtime > dst.stat().st_mtime)


def web_image(src: Path, dst: Path) -> tuple[int, int] | None:
    if not src.exists():
        return None
    if newer(src, dst):
        try:
            im = Image.open(src).convert("L").reduce(WEB_REDUCE)
        except OSError:
            # still downloading: the file is incomplete, try again next build
            return None
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix(".tmp.jpg")
        im.save(tmp, "JPEG", quality=80, optimize=True, progressive=True)
        os.replace(tmp, dst)
    if not dst.exists():
        return None
    with Image.open(dst) as im:
        return im.size


def lines_overlay(tracks_path: Path, dst: Path, size: tuple[int, int]) -> None:
    if not tracks_path.exists() or not newer(tracks_path, dst):
        return
    tr = json.loads(tracks_path.read_text())
    # tracks are in working pixels = ds * ds8 pixels; web pixels = ds8 / WEB_REDUCE
    k = tr["ds"] / WEB_REDUCE
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    width = max(2, int(round(tr["pitch_px"] * k * 0.07)))
    for t in tr["tracks"]:
        u = np.asarray(t["u"], float) * k
        v = np.asarray(t["v"], float) * k
        step = max(1, len(u) // 400)
        pts = list(zip(u[::step].tolist(), v[::step].tolist()))
        if len(pts) >= 2:
            d.line(pts, fill=LINE_RGBA, width=width, joint="curve")
    dst.parent.mkdir(parents=True, exist_ok=True)
    im.save(dst, "PNG", optimize=True)


def lines_json(tracks_path: Path, dst: Path, size: tuple[int, int]) -> None:
    """Text lines as simplified polylines in web-image pixels, for a crisp
    vector overlay that stays sharp at any zoom."""
    if not tracks_path.exists() or not newer(tracks_path, dst):
        return
    tr = json.loads(tracks_path.read_text())
    k = tr["ds"] / WEB_REDUCE
    cm_per_work_px = 8 * tr["ds"] * UM_PER_FULL_PX * 1e-4
    lines = []
    for i, t in enumerate(tr["tracks"], start=1):
        u = np.asarray(t["u"], float)
        v = np.asarray(t["v"], float)
        step = max(1, len(u) // 90)
        idx = list(range(0, len(u), step))
        if idx[-1] != len(u) - 1:
            idx.append(len(u) - 1)
        pts = [[round(float(u[j] * k), 1), round(float(v[j] * k), 1)] for j in idx]
        lines.append({"id": i, "pts": pts, "len_cm": round(float((u[-1] - u[0]) * cm_per_work_px), 1)})
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps({"w": size[0], "h": size[1], "lines": lines}, separators=(",", ":")))


def thumb(src: Path, dst: Path, width: int = 420) -> bool:
    """Small frame for the contact sheet."""
    if not src.exists():
        return False
    if newer(src, dst):
        try:
            im = Image.open(src).convert("L")
        except OSError:
            return False
        im = im.resize((width, max(1, round(im.height * width / im.width))), Image.LANCZOS)
        dst.parent.mkdir(parents=True, exist_ok=True)
        im.save(dst, "JPEG", quality=82, optimize=True)
    return dst.exists()


HERO_SEG = "20260623141924-w010-027"
HERO_CROP = (2600, 200, 9000, 2550)   # ds8 pixels of the hero text band
HERO_W = 2600


def hero_text() -> None:
    src = DATA / HERO_SEG / "ink-2.4um-ds8.jpg"
    dst = OUT / "hero-text.jpg"
    if not src.exists() or (dst.exists() and dst.stat().st_mtime > Path(__file__).stat().st_mtime and not newer(src, dst)):
        return
    x0, y0, x1, y1 = HERO_CROP
    im = Image.open(src).convert("L").crop((x0, y0, x1, y1))
    im = im.resize((HERO_W, round((y1 - y0) * HERO_W / (x1 - x0))), Image.LANCZOS)
    im.save(dst, "JPEG", quality=86, optimize=True, progressive=True)


def hero_lines() -> None:
    """Our real traced lines that fall inside the hero text band, in band pixels."""
    tracks = WORK / f"{HERO_SEG}-tracks.json"
    dst = OUT / "hero-lines.json"
    if not tracks.exists() or (dst.exists() and dst.stat().st_mtime > Path(__file__).stat().st_mtime and not newer(tracks, dst)):
        return
    tr = json.loads(tracks.read_text())
    x0, y0, x1, y1 = HERO_CROP
    k = HERO_W / (x1 - x0)
    h = round((y1 - y0) * k)
    lines = []
    for t in tr["tracks"]:
        u = np.asarray(t["u"], float) * tr["ds"]
        v = np.asarray(t["v"], float) * tr["ds"]
        keep = (u >= x0) & (u <= x1) & (v >= y0) & (v <= y1)
        if keep.sum() < 8:
            continue
        uu, vv = (u[keep] - x0) * k, (v[keep] - y0) * k
        if uu.max() - uu.min() < 150:   # skip fragments clipped at the band edge
            continue
        step = max(1, len(uu) // 60)
        lines.append([[round(float(a), 1), round(float(b), 1)] for a, b in zip(uu[::step], vv[::step])])
    dst.write_text(json.dumps({"w": HERO_W, "h": h, "lines": lines}, separators=(",", ":")))


def section_stats(seg: str) -> dict:
    s: dict = {}
    tracks = WORK / f"{seg}-tracks.json"
    if tracks.exists():
        tr = json.loads(tracks.read_text())
        full_per_work = 8 * tr["ds"]
        lens = [t["u"][-1] - t["u"][0] for t in tr["tracks"]]
        s["lines"] = len(tr["tracks"])
        s["line_length_m"] = round(sum(lens) * full_per_work * UM_PER_FULL_PX * 1e-6, 2)
        s["pitch_mm"] = round(tr["pitch_px"] * full_per_work * UM_PER_FULL_PX * 1e-3, 2)
    pcl = WORK / f"{seg}-inkwind-same_windings.json"
    if pcl.exists():
        d = json.loads(pcl.read_text())
        n_points = sum(len(c["points"]) for c in d["collections"].values())
        if n_points:
            s["placed_3d"] = True
            s["strips"] = len(d["collections"])
            s["points"] = n_points
    stats = WORK / f"{seg}-inkwind-stats.json"
    if stats.exists():
        st = json.loads(stats.read_text())
        s["wrap_strips"] = st.get("strips_wrapping_one_turn")
        s["median_turns"] = st.get("median_turns")
    val = WORK / f"{seg}-inkwind-validation.json"
    if val.exists():
        v = json.loads(val.read_text())
        s["human_check"] = {"checked": v.get("pairs_checked", 0), "agree": v.get("pairs_agree", 0)}
    ct = WORK / f"{seg}-ct-check.json"
    if ct.exists():
        c = json.loads(ct.read_text())

        def summ(rows, expect):
            sn = [r for r in rows if r.get("snapped")]
            return {"conclusive": len(sn), "as_expected": sum(1 for r in sn if r["between"] == expect),
                    "inconclusive": len(rows) - len(sn)}

        s["ct_check"] = {"one_turn": summ(c.get("one_turn", []), 0),
                         "control_two_turns": summ(c.get("two_turns", []), 1),
                         "trusted": False}
    return s


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", default=None, help="append a progress note")
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    log_path = OUT / "log.json"
    log = json.loads(log_path.read_text()) if log_path.exists() else []
    if args.log:
        log.append({"time": dt.datetime.now().astimezone().isoformat(timespec="minutes"), "text": args.log})
        log_path.write_text(json.dumps(log, indent=1))

    chunks = [c.strip() for c in (DATA / "chunks.txt").read_text().split() if c.strip()]
    sections = []
    for seg in chunks:
        m = re.search(r"w(\d{3})-(\d{3})$", seg)
        if not m:
            continue
        sid = f"w{m.group(1)}-{m.group(2)}"
        base = OUT / "sections" / sid
        raw = web_image(DATA / seg / "raw-2.4um-ds8.jpg", base / "raw.jpg")
        ink = web_image(DATA / seg / "ink-2.4um-ds8.jpg", base / "ink.jpg")
        size = ink or raw
        if size and ink:
            lines_json(WORK / f"{seg}-tracks.json", base / "lines.json", size)
        has_thumb = thumb(DATA / seg / "ink-2.4um-ds8.jpg", base / "thumb.jpg") or \
            thumb(DATA / seg / "raw-2.4um-ds8.jpg", base / "thumb.jpg")
        sections.append({
            "id": sid,
            "turns": [int(m.group(1)), int(m.group(2))],
            "segment": seg,
            "size": list(size) if size else None,
            "images": {
                "raw": f"data/sections/{sid}/raw.jpg" if raw else None,
                "ink": f"data/sections/{sid}/ink.jpg" if ink else None,
                "lines": f"data/sections/{sid}/lines.json" if (base / "lines.json").exists() else None,
                "thumb": f"data/sections/{sid}/thumb.jpg" if has_thumb else None,
            },
            "ours": section_stats(seg),
        })
        print(f"{sid}: raw {'ok' if raw else '-'} ink {'ok' if ink else '-'} "
              f"lines {sections[-1]['ours'].get('lines', '-')}")

    hero_text()
    hero_lines()
    ours = [s["ours"] for s in sections]
    totals = {
        "sections": len(sections),
        "sections_with_lines": sum(1 for o in ours if o.get("lines")),
        "lines": sum(o.get("lines", 0) for o in ours),
        "line_length_m": round(sum(o.get("line_length_m", 0) for o in ours), 1),
        "sections_placed_3d": sum(1 for o in ours if o.get("placed_3d")),
        "points": sum(o.get("points", 0) for o in ours),
        "human_checked": sum(o.get("human_check", {}).get("checked", 0) for o in ours),
        "human_agree": sum(o.get("human_check", {}).get("agree", 0) for o in ours),
        "proven_independently": 0,
    }
    status = {
        "updated": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "scroll": SCROLL,
        "challenge": CHALLENGE,
        "sections": sections,
        "totals": totals,
        "log": log[-40:],
    }
    tmp = OUT / "status.json.tmp"
    tmp.write_text(json.dumps(status, indent=1))
    os.replace(tmp, OUT / "status.json")
    print(f"status.json: {totals}")


if __name__ == "__main__":
    main()
