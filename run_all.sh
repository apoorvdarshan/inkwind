#!/usr/bin/env bash
# Trace text lines, place them in 3D and compare with human layer marks for
# every stretch of one generation of the unrolled scroll.
#   ./run_all.sh [gen0623|gen0701]      (default gen0623)
# Data comes from fetch_gen.py (DATA/<gen>/<segment>/...); outputs go to WORK/<gen>.
set -u
cd "$(dirname "$0")"
GEN=${1:-gen0623}
DATA=~/vesuvius/data/PHercParis4/$GEN
WORK=~/vesuvius/work/$GEN
S=~/vesuvius/data/PHercParis4/spiral
mkdir -p "$WORK"
done_n=0
while read -r seg; do
  [ -z "$seg" ] && continue
  ink="$DATA/$seg/ink-2.4um-ds8.jpg"
  tracks="$WORK/$seg-tracks.json"
  mesh="$DATA/$seg/mesh-2.4um"
  if [ ! -f "$tracks" ] && [ -f "$ink" ]; then
    echo "== tracing $seg"
    uv run python prototype_lines.py "$ink" "$WORK/$seg" --ds 4 --mode phase 2>&1 | tail -1
  fi
  if [ ! -f "$tracks" ] || [ ! -f "$mesh/z.tif" ]; then
    echo "skip $seg (no tracks or mesh)"
    continue
  fi
  echo "== placing $seg"
  uv run python export_pcl.py "$tracks" "$mesh" "$WORK/$seg-inkwind" \
    --umbilicus "$S/umbilicus.json" --human "$S/relative_windings.json" "$S/abs_winding.json" \
    2>&1 | grep -v '^  agree' | head -12
  done_n=$((done_n + 1))
done < "$DATA/chunks.txt"
echo "placed $done_n stretches of $GEN"
echo ALL_DONE
