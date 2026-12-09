"""Pairs on our lines where the X-ray model disagrees cleanly: both ends on
papyrus (lasagna cos >= 0.5), a short vertical offset (< 150 um), and the
count off by about one whole turn. These are the places worth an expert's look.

  uv run python flagged_pairs.py --gen gen0701   -> WORK/<gen>/flagged-pairs.json (pair_cards.py input)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

HOME = Path.home() / "vesuvius"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gen", default="gen0701")
    args = ap.parse_args()
    W = HOME / "work" / args.gen
    d = json.load(open(W / "lasagna-check.json"))
    v = json.load(open(W / "lasagna-report.json"))["variant"]
    flagged = [p for p in d["pairs"] if p["source"] == "ours" and p.get(v) is not None
               and round(p[v]) != p["k"] and min(p["cos_p"], p["cos_q"]) > 0.5
               and abs(p["q"][2] - p["p"][2]) * 9.6 < 150 and abs(abs(p[v] - p["k"]) - 1) < 0.25]
    json.dump({"pairs": flagged, "variants": d["variants"]}, open(W / "flagged-pairs.json", "w"))
    for p in flagged:
        print(p["segment"][-8:], p["collection"], "k", p["k"], "est", p[v])
    print(f"{len(flagged)} flagged pairs -> {W / 'flagged-pairs.json'}")


if __name__ == "__main__":
    main()
