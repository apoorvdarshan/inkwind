#!/usr/bin/env bash
# X-ray (lasagna) check of one generation's text-line turn counts, the report,
# and the controls on the same meshes.
#   ./run_checks.sh [gen0623|gen0701]
set -eu
cd "$(dirname "$0")"
GEN=${1:-gen0623}
W=~/vesuvius/work/$GEN
S=~/vesuvius/data/PHercParis4/spiral
uv run python lasagna_check.py --human "$S/relative_windings.json" --umbilicus "$S/umbilicus.json" \
  --pcl "$W/*-inkwind-same_windings.json" --out "$W/lasagna-check.json"
uv run python lasagna_report.py "$W/lasagna-check.json" --out "$W/lasagna-report.json"
uv run python fit_twins.py --gen "$GEN" --check "$W/lasagna-check.json" --out "$W/lasagna-twins.json"
echo CHECKS_DONE
