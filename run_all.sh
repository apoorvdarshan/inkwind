#!/usr/bin/env bash
# Place every stretch's text lines in 3D, compare with human layer marks,
# and refresh the progress site after each stretch.
set -u
cd "$(dirname "$0")"
DATA=~/vesuvius/data/PHercParis4/gen0623
WORK=~/vesuvius/work/gen0623
S=~/vesuvius/data/PHercParis4/spiral
done_n=0
while read -r seg; do
  [ -z "$seg" ] && continue
  tracks="$WORK/$seg-tracks.json"
  mesh="$DATA/$seg/mesh-2.4um"
  if [ ! -f "$tracks" ] || [ ! -f "$mesh/z.tif" ]; then
    echo "skip $seg (no tracks or mesh)"
    continue
  fi
  echo "== $seg"
  uv run python export_pcl.py "$tracks" "$mesh" "$WORK/$seg-inkwind" \
    --umbilicus "$S/umbilicus.json" --human "$S/relative_windings.json" "$S/abs_winding.json" \
    2>&1 | grep -v '^  agree' | head -12
  done_n=$((done_n + 1))
  uv run python build_site.py >/dev/null 2>&1
done < "$DATA/chunks.txt"
uv run python build_site.py --log "Placed text lines in 3D for $done_n stretches and compared them with human layer marks." | tail -1
echo ALL_DONE
