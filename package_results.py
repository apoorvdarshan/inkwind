"""Copy the deliverables of each generation into results/<gen>/ in this repo.

  results/<gen>/constraints/<segment>-inkwind-same_windings.json   point collections to ingest
  results/<gen>/lines/<segment>-inkwind-lines.json                 one row per line (filtering)
  results/<gen>/summary.json                                       headline numbers of that generation
  results/compare-0623-0701.json                                   does the July unrolling keep June's text (and back)

  uv run python package_results.py
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

HOME = Path.home() / "vesuvius"
ROOT = Path(__file__).resolve().parent / "results"
GENS = {"gen0623": "23 June 2026", "gen0701": "1 July 2026"}


def main() -> None:
    for gen, label in GENS.items():
        W = HOME / "work" / gen
        chunks = (HOME / "data" / "PHercParis4" / gen / "chunks.txt").read_text().split()
        out = ROOT / gen
        for sub in ("constraints", "lines"):
            (out / sub).mkdir(parents=True, exist_ok=True)
        n_files = n_points = n_lines = 0
        for seg in chunks:
            src = W / f"{seg}-inkwind-same_windings.json"
            if src.exists():
                shutil.copy2(src, out / "constraints" / src.name)
                d = json.load(open(src))
                n_files += 1
                n_lines += len(d["collections"])
                n_points += sum(len(c["points"]) for c in d["collections"].values())
            lt = W / f"{seg}-inkwind-lines.json"
            if lt.exists():
                shutil.copy2(lt, out / "lines" / lt.name)
        summary = {"generation": label, "files": n_files, "collections": n_lines, "points": n_points}
        rep = W / "lasagna-report.json"
        if rep.exists():
            r = json.load(open(rep))
            summary["xray_check"] = {"counter": r["variant"],
                                     "human_pairs": {"n": r["human"]["measured"], "agree": r["human"]["agree"],
                                                     "by_turns_apart": r["human"]["by_k"]},
                                     "our_pairs": {"n": r["ours"]["compared"], "agree": r["ours"]["agree"],
                                                   "pct": r["ours"]["observed_pct"], "ci95": r["ours"]["observed_ci"],
                                                   "by_turns_apart": r["ours"]["by_k"], "lines": r["ours"]["lines"]}}
        tw = W / "lasagna-twins.json"
        if tw.exists():
            t = json.load(open(tw))
            v = t["variant"]
            summary["xray_controls"] = {}
            for g, rows in t["groups"].items():
                m = [x for x in rows if x.get(v) is not None]
                summary["xray_controls"][g] = {"n": len(m), "agree": sum(round(x[v]) == x["k"] for x in m)}
        ls = W / "lines-summary.json"
        if ls.exists():
            summary["lines"] = json.load(open(ls))
        ov = sorted(W.glob("*-overlaps.json"))
        if ov:
            cl = [c for f in ov for c in json.load(open(f))["clusters"]]
            summary["pinches_within_30um"] = {"stretches": len(ov), "places": len(cl),
                                              "area_mm2": round(sum(c["area_mm2"] for c in cl), 1)}
            pc = HOME / "work" / "pinch-compare.json"
            if pc.exists():
                t = json.load(open(pc))["totals"]
                if gen == "gen0623":
                    summary["pinches_within_30um"]["surface_pct"] = round(100 * t["june_pinch"] / t["june_area"], 3)
                else:
                    summary["pinches_within_30um"]["surface_pct_same_height_as_june"] = round(100 * t["july_pinch_in"] / t["july_area_in"], 3)
                    summary["pinches_within_30um"]["surface_pct_all"] = round(100 * t["july_pinch"] / t["july_area"], 3)
        json.dump(summary, open(out / "summary.json", "w"), indent=1)
        print(gen, json.dumps(summary)[:300])
    for name in ("compare-0623-0701.json", "pinch-compare.json"):
        src = HOME / "work" / name
        if src.exists():
            shutil.copy2(src, ROOT / name)


if __name__ == "__main__":
    main()
