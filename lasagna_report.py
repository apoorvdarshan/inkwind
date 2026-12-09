"""Turn lasagna_check.py output into the numbers we report.

1. Pick the counter variant by its accuracy on human pairs only.
2. Human accuracy per (radius band, k) is the counter's own reliability.
3. Expected score for our pairs if they were exactly as right as human labels:
   human accuracy per stratum, weighted by where our pairs fall.
4. Observed score for our pairs, with a 95% interval from resampling whole text
   lines (pairs on one line share its fate) and whole human collections.

  uv run python lasagna_report.py ~/vesuvius/work/lasagna-check.json --out ~/vesuvius/work/lasagna-report.json
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict

import numpy as np

BANDS_MM = [0, 3, 5, 8, 13, 99]


def band(r_um: float) -> int:
    return int(np.searchsorted(BANDS_MM, r_um / 1000, side="right") - 1)


def correct(p: dict, v: str) -> bool:
    return round(p[v]) == p["k"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("check_json")
    ap.add_argument("--out", required=True)
    ap.add_argument("--boot", type=int, default=2000)
    args = ap.parse_args()

    d = json.load(open(args.check_json))
    pairs = d["pairs"]
    human = [p for p in pairs if p["source"] == "human"]
    ours = [p for p in pairs if p["source"] == "ours"]

    # 1. variant chosen on human pairs only: exact rate among all human pairs (unmeasured counts as wrong)
    scores = {v: float(np.mean([p.get(v) is not None and correct(p, v) for p in human])) for v in d["variants"]}
    best = max(scores, key=scores.get)
    print("human accuracy by variant (all pairs, unmeasured = wrong):")
    for v, s in sorted(scores.items(), key=lambda x: -x[1]):
        print(f"  {v:18s} {100 * s:5.1f}%{'   <- chosen' if v == best else ''}")

    def measured(rows):
        return [p for p in rows if p.get(best) is not None]

    hm, om = measured(human), measured(ours)

    # 2. human reliability per stratum
    strata = defaultdict(list)
    for p in hm:
        strata[(band(p["radius_um"]), p["k"])].append(correct(p, best))
    acc = {s: float(np.mean(v)) for s, v in strata.items()}

    # 3. expected vs observed for ours
    def expected(rows):
        vals = [acc.get((band(p["radius_um"]), p["k"])) for p in rows]
        vals = [v for v in vals if v is not None]
        return float(np.mean(vals)) if vals else None

    def observed(rows):
        return float(np.mean([correct(p, best) for p in rows])) if rows else None

    covered = [p for p in om if (band(p["radius_um"]), p["k"]) in acc]
    exp_all, obs_all = expected(covered), observed(covered)

    # 4. cluster bootstrap: resample our lines and human collections
    rng = np.random.default_rng(0)
    by_line = defaultdict(list)
    for p in covered:
        by_line[(p["segment"], p["collection"])].append(p)
    by_coll = defaultdict(list)
    for p in hm:
        by_coll[p["collection"]].append(p)
    lines, colls = list(by_line), list(by_coll)
    diffs, obs_s, exp_s = [], [], []
    for _ in range(args.boot):
        hs = [p for c in rng.choice(len(colls), len(colls)) for p in by_coll[colls[c]]]
        st = defaultdict(list)
        for p in hs:
            st[(band(p["radius_um"]), p["k"])].append(correct(p, best))
        a = {s: float(np.mean(v)) for s, v in st.items()}
        os_ = [p for c in rng.choice(len(lines), len(lines)) for p in by_line[lines[c]]]
        ev = [a.get((band(p["radius_um"]), p["k"])) for p in os_]
        ev = [v for v in ev if v is not None]
        if not ev:
            continue
        o, e = float(np.mean([correct(p, best) for p in os_])), float(np.mean(ev))
        obs_s.append(o)
        exp_s.append(e)
        diffs.append(o - e)
    ci = lambda x: [round(100 * float(np.percentile(x, 2.5)), 1), round(100 * float(np.percentile(x, 97.5)), 1)]

    print(f"\nchosen counter: {best}")
    print("human pairs by radius band and k (the counter's own accuracy):")
    for (b_, k), v in sorted(strata.items()):
        lo, hi = BANDS_MM[b_], BANDS_MM[b_ + 1]
        n_ours = sum(1 for p in covered if band(p["radius_um"]) == b_ and p["k"] == k)
        o = [correct(p, best) for p in covered if band(p["radius_um"]) == b_ and p["k"] == k]
        print(f"  {lo:>2}-{hi:<2} mm k={k}: human {100 * np.mean(v):5.1f}% of {len(v):4d}   ours {100 * np.mean(o) if o else float('nan'):5.1f}% of {n_ours}")
    print(f"\nours: observed {100 * obs_all:.1f}% (95% CI {ci(obs_s)}) vs expected if as right as human labels "
          f"{100 * exp_all:.1f}% (95% CI {ci(exp_s)}); difference {100 * (obs_all - exp_all):+.1f} points (95% CI {ci(diffs)})")
    print(f"pairs measured: ours {len(om)}/{len(ours)} ({len(covered)} in strata with human data), "
          f"human {len(hm)}/{len(human)}; our lines {len(lines)}, human collections {len(colls)}")

    # per segment, for the site
    per_seg = {}
    for seg in sorted({p["segment"] for p in ours}):
        rows = [p for p in covered if p["segment"] == seg]
        if not rows:
            continue
        per_seg[seg] = {"pairs": len(rows), "agree": int(sum(correct(p, best) for p in rows)),
                        "expected_pct": round(100 * expected(rows), 1), "observed_pct": round(100 * observed(rows), 1),
                        "lines": len({p["collection"] for p in rows})}
        print(f"  {seg}: {per_seg[seg]}")

    rep = {
        "variant": best,
        "variant_scores_human": {v: round(100 * s, 2) for v, s in scores.items()},
        "human": {"pairs": len(human), "measured": len(hm), "collections": len(colls),
                  "agree": int(sum(correct(p, best) for p in hm)),
                  "by_k": {str(k): {"n": sum(1 for p in hm if p["k"] == k),
                                    "agree": int(sum(correct(p, best) for p in hm if p["k"] == k))} for k in (1, 2, 3)},
                  "strata": [{"band_mm": [BANDS_MM[b_], BANDS_MM[b_ + 1]], "k": k, "n": len(v),
                              "agree_pct": round(100 * float(np.mean(v)), 1)} for (b_, k), v in sorted(strata.items())]},
        "ours": {"pairs": len(ours), "measured": len(om), "compared": len(covered), "lines": len(lines),
                 "agree": int(sum(correct(p, best) for p in covered)),
                 "by_k": {str(k): {"n": sum(1 for p in covered if p["k"] == k),
                                   "agree": int(sum(correct(p, best) for p in covered if p["k"] == k))} for k in (1, 2, 3)},
                 "observed_pct": round(100 * obs_all, 1), "observed_ci": ci(obs_s),
                 "expected_pct": round(100 * exp_all, 1), "expected_ci": ci(exp_s),
                 "difference_pts": round(100 * (obs_all - exp_all), 1), "difference_ci": ci(diffs)},
        "per_segment": per_seg,
    }
    json.dump(rep, open(args.out, "w"), indent=1)
    print("wrote", args.out)


if __name__ == "__main__":
    main()
