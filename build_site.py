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
SITE = Path(__file__).resolve().parent / "site"
OUT = SITE / "data"
WEB_REDUCE = 3            # ds8 -> ds24 for the web
UM_PER_FULL_PX = 2.4      # full-resolution render pixel = 2.4 um on the papyrus
LINE_RGBA = (91, 141, 239, 235)


class Gen:
    """One published generation of the spiral unrolling (a set of segments)."""

    def __init__(self, gid: str, label: str, short: str):
        self.id, self.label, self.short = gid, label, short
        self.data = HOME / "data" / "PHercParis4" / gid
        self.work = HOME / "work" / gid
        self.out = OUT / gid                     # web files of this generation
        self.url = f"data/{gid}"
        self.ct_report = self.work / "lasagna-report.json"    # lasagna_report.py
        self.ct_twins = self.work / "lasagna-twins.json"      # fit_twins.py
        self.cards = self.out / "cards"                       # pair_cards.py --out here
        self._twins = None


GENS = [Gen("gen0701", "1 July 2026", "1 July"), Gen("gen0623", "23 June 2026", "23 June")]   # newest first
DEFAULT_GEN = os.environ.get("INKWIND_GEN", "gen0701")
HERO_GEN = GENS[1]                   # the opening film is cut from a June stretch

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
    src = HERO_GEN.data / HERO_SEG / "ink-2.4um-ds8.jpg"
    dst = OUT / "hero-text.jpg"
    if not src.exists() or (dst.exists() and dst.stat().st_mtime > Path(__file__).stat().st_mtime and not newer(src, dst)):
        return
    x0, y0, x1, y1 = HERO_CROP
    im = Image.open(src).convert("L").crop((x0, y0, x1, y1))
    im = im.resize((HERO_W, round((y1 - y0) * HERO_W / (x1 - x0))), Image.LANCZOS)
    im.save(dst, "JPEG", quality=86, optimize=True, progressive=True)


def hero_lines() -> None:
    """Our real traced lines that fall inside the hero text band, in band pixels."""
    tracks = HERO_GEN.work / f"{HERO_SEG}-tracks.json"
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


def ct_report(g: Gen) -> dict | None:
    return json.loads(g.ct_report.read_text()) if g.ct_report.exists() else None


def twin_stats(g: Gen) -> dict:
    """Agreement per group (line, row_twin, random_twin), overall and per segment."""
    if g._twins is None:
        g._twins = {"all": {}, "per_segment": {}}
        if g.ct_twins.exists():
            tw = json.loads(g.ct_twins.read_text())
            v = tw.get("variant", "vote5_hilbert")
            for grp, rows in tw["groups"].items():
                for key, sel in [("all", rows)] + [(seg, [r for r in rows if r.get("segment") == seg])
                                                   for seg in sorted({r.get("segment") for r in rows})]:
                    m = [r for r in sel if r.get(v) is not None]
                    if not m:
                        continue
                    st = {"pairs": len(m), "agree": int(sum(round(r[v]) == r["k"] for r in m))}
                    st["pct"] = round(100 * st["agree"] / st["pairs"], 1)
                    if key == "all":
                        g._twins["all"][grp] = st
                    else:
                        g._twins["per_segment"].setdefault(key, {})[grp] = st
            # paired comparison: each line pair and its row twin share a start point
            from scipy.stats import binomtest
            key = lambda r: (r["segment"], r["collection"], round(r["p"][0], 2), round(r["p"][1], 2), r["k"])
            line = {key(r): round(r[v]) == r["k"] for r in tw["groups"].get("line", []) if r.get(v) is not None}
            row = {key(r): round(r[v]) == r["k"] for r in tw["groups"].get("row_twin", []) if r.get(v) is not None}
            ks = [k for k in line if k in row]
            if ks:
                a = sum(line[k] and not row[k] for k in ks)
                b = sum(row[k] and not line[k] for k in ks)
                g._twins["paired"] = {"n": len(ks), "line_pct": round(100 * sum(line[k] for k in ks) / len(ks), 1),
                                      "row_pct": round(100 * sum(row[k] for k in ks) / len(ks), 1),
                                      "only_line": a, "only_row": b,
                                      "p": round(float(binomtest(a, a + b, 0.5).pvalue), 3) if a + b else 1.0}
    return g._twins


def ct_summary(g: Gen) -> dict | None:
    """Headline numbers of the CT check, its controls and the picture cards."""
    rep = ct_report(g)
    if not rep:
        return None
    h, o = rep["human"], rep["ours"]
    out = {
        "method": "lasagna layer phase (CT-only 3D U-Net), 5-line vote on the analytic-signal phase",
        "variant": rep["variant"],
        "human": {"pairs": h["pairs"], "agree": h["agree"], "pct": round(100 * h["agree"] / max(h["measured"], 1), 1),
                  "collections": h["collections"], "by_k": h["by_k"]},
        "ours": {"pairs": o["compared"], "agree": o["agree"], "pct": o["observed_pct"], "ci": o["observed_ci"],
                 "expected_pct": o["expected_pct"], "expected_ci": o["expected_ci"],
                 "difference_pts": o["difference_pts"], "difference_ci": o["difference_ci"],
                 "lines": o["lines"], "by_k": o["by_k"]},
    }
    if twin_stats(g)["all"]:
        out["twins"] = twin_stats(g)["all"]
    if twin_stats(g).get("paired"):
        out["paired"] = twin_stats(g)["paired"]
    cards = []
    for idx in sorted(g.cards.glob("*.json")) if g.cards.exists() else []:
        d = json.loads(idx.read_text())
        for c in d["cards"]:
            cards.append({**c, "src": f"{g.url}/cards/{c['file']}", "group": idx.stem, "estimate": c.get(d["variant"])})
    out["cards"] = cards
    return out


def quality(g: Gen) -> dict:
    """Fit-quality numbers of a generation that do not depend on our lines."""
    q: dict = {}
    ov = sorted(g.work.glob("*-overlaps.json"))
    if ov:
        cl = [c for f in ov for c in json.loads(f.read_text())["clusters"]]
        q["pinches"] = {"stretches": len(ov), "clusters": len(cl), "area_mm2": round(sum(c["area_mm2"] for c in cl), 2)}
    # how much of this generation's traced text the other generation's surface also runs over
    cg = HOME / "work" / "compare-0623-0701.json"
    if cg.exists():
        st = json.loads(cg.read_text())["stretches"].values()
        key = "a_text_on_b" if g.id == "gen0623" else "b_text_on_a"
        kept = sum(r[key]["kept"] for r in st if r[key])
        cov = sum(r[key]["covered"] for r in st if r[key])
        if cov:
            q["text_kept_by_other_pct"] = round(100 * kept / cov, 1)
            q["text_compared_points"] = cov
    # share of surface pinched over the height both unrollings cover (work/pinch-compare.json)
    pc = HOME / "work" / "pinch-compare.json"
    if pc.exists():
        t = json.loads(pc.read_text())["totals"]
        if g.id == "gen0623":
            q["pinch_pct"] = round(100 * t["june_pinch"] / t["june_area"], 2)
        elif g.id == "gen0701":
            q["pinch_pct"] = round(100 * t["july_pinch_in"] / t["july_area_in"], 2)
            q["pinch_pct_all"] = round(100 * t["july_pinch"] / t["july_area"], 2)
    return q


def section_stats(g: Gen, seg: str) -> dict:
    s: dict = {}
    tracks = g.work / f"{seg}-tracks.json"
    if tracks.exists():
        tr = json.loads(tracks.read_text())
        full_per_work = 8 * tr["ds"]
        lens = [t["u"][-1] - t["u"][0] for t in tr["tracks"]]
        s["lines"] = len(tr["tracks"])
        s["line_length_m"] = round(sum(lens) * full_per_work * UM_PER_FULL_PX * 1e-6, 2)
        s["pitch_mm"] = round(tr["pitch_px"] * full_per_work * UM_PER_FULL_PX * 1e-3, 2)
    pcl = g.work / f"{seg}-inkwind-same_windings.json"
    if pcl.exists():
        d = json.loads(pcl.read_text())
        n_points = sum(len(c["points"]) for c in d["collections"].values())
        if n_points:
            s["placed_3d"] = True
            s["strips"] = len(d["collections"])
            s["points"] = n_points
    stats = g.work / f"{seg}-inkwind-stats.json"
    if stats.exists():
        st = json.loads(stats.read_text())
        s["wrap_strips"] = st.get("strips_wrapping_one_turn")
        s["median_turns"] = st.get("median_turns")
    val = g.work / f"{seg}-inkwind-validation.json"
    if val.exists():
        v = json.loads(val.read_text())
        s["human_check"] = {"checked": v.get("pairs_checked", 0), "agree": v.get("pairs_agree", 0)}
    rep = ct_report(g)
    if rep and seg in rep.get("per_segment", {}):
        c = rep["per_segment"][seg]
        s["ct_check"] = {"pairs": c["pairs"], "agree": c["agree"], "observed_pct": c["observed_pct"],
                         "expected_pct": c["expected_pct"], "lines": c["lines"]}
        rt = twin_stats(g)["per_segment"].get(seg, {}).get("row_twin")
        if rt:
            s["ct_check"]["row_twin"] = rt
    return s


def build_gen(g: Gen) -> dict | None:
    if not (g.data / "chunks.txt").exists():
        return None
    chunks = [c.strip() for c in (g.data / "chunks.txt").read_text().split() if c.strip()]
    sections = []
    for seg in chunks:
        m = re.search(r"w(\d{3})-(\d{3})$", seg)
        if not m:
            continue
        sid = f"w{m.group(1)}-{m.group(2)}"
        base = g.out / "sections" / sid
        raw = web_image(g.data / seg / "raw-2.4um-ds8.jpg", base / "raw.jpg")
        ink = web_image(g.data / seg / "ink-2.4um-ds8.jpg", base / "ink.jpg")
        size = ink or raw
        if size and ink:
            lines_json(g.work / f"{seg}-tracks.json", base / "lines.json", size)
        has_thumb = thumb(g.data / seg / "ink-2.4um-ds8.jpg", base / "thumb.jpg") or \
            thumb(g.data / seg / "raw-2.4um-ds8.jpg", base / "thumb.jpg")
        sections.append({
            "id": sid,
            "turns": [int(m.group(1)), int(m.group(2))],
            "segment": seg,
            "size": list(size) if size else None,
            "images": {
                "raw": f"{g.url}/sections/{sid}/raw.jpg" if raw else None,
                "ink": f"{g.url}/sections/{sid}/ink.jpg" if ink else None,
                "lines": f"{g.url}/sections/{sid}/lines.json" if (base / "lines.json").exists() else None,
                "thumb": f"{g.url}/sections/{sid}/thumb.jpg" if has_thumb else None,
            },
            "ours": section_stats(g, seg),
        })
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
        "ct_pairs": sum(o.get("ct_check", {}).get("pairs", 0) for o in ours),
        "ct_agree": sum(o.get("ct_check", {}).get("agree", 0) for o in ours),
    }
    print(f"{g.id}: {totals}")
    return {"id": g.id, "label": g.label, "short": g.short, "sections": sections, "totals": totals,
            "ct_check": ct_summary(g), "quality": quality(g)}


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

    gens = [b for b in (build_gen(g) for g in GENS) if b]
    hero_text()
    hero_lines()
    default = next((b for b in gens if b["id"] == DEFAULT_GEN), gens[0])
    status = {
        "updated": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "scroll": SCROLL,
        "challenge": CHALLENGE,
        "generations": gens,
        "default_gen": default["id"],
        # the default generation's view, for readers that ignore "generations"
        "sections": default["sections"],
        "totals": default["totals"],
        "ct_check": default["ct_check"],
        "log": log[-40:],
    }
    tmp = OUT / "status.json.tmp"
    tmp.write_text(json.dumps(status, indent=1))
    os.replace(tmp, OUT / "status.json")


if __name__ == "__main__":
    main()
