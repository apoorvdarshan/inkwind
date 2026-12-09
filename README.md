# inkwind

Turns readable text in Herculaneum scroll ink renders into winding constraints
for the Vesuvius Challenge spiral fit.

A line of text is written along one continuous papyrus sheet. `inkwind` finds
text lines in a flattened ink-prediction image, maps them onto the segment's
3D mesh, and exports them as VC3D same-winding point collections. In inner
windings a line is longer than one turn, so each line also says how many
windings separate its points.

Status: prototype, tested on PHerc. Paris. 4 windings 10–27.

## Run

```sh
uv run python prototype_lines.py INK_DS8.jpg OUT/lines --ds 4
uv run python export_pcl.py OUT/lines-tracks.json MESH.tifxyz OUT/inkwind \
    --umbilicus umbilicus.json --human relative_windings.json abs_winding.json
```
