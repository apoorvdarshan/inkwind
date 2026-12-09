# inkwind

Turns readable text in Herculaneum scroll ink renders into winding constraints
for the Vesuvius Challenge spiral fit.

A line of text is written along one continuous papyrus sheet. `inkwind` finds
text lines in a flattened ink-prediction image, maps them onto the segment's
3D mesh, and exports them as VC3D same-winding point collections. In inner
windings a line is longer than one turn, so each line also says how many
windings separate its points.

Status: prototype, run on all 27 June-23 segments of PHerc. Paris. 4
(windings 10–129).

## Run

```sh
# 1. text lines in a flattened ink render (ds8 JPEG)
uv run python prototype_lines.py INK_DS8.jpg OUT/lines --ds 4
# 2. 3D strips on the render's mesh, as VC3D point collections
uv run python export_pcl.py OUT/lines-tracks.json MESH.tifxyz OUT/inkwind \
    --umbilicus umbilicus.json --human relative_windings.json abs_winding.json
```

`export_pcl.py` writes `OUT/inkwind-same_windings.json` (the constraints, in
the 9.6 µm spiral-input frame), `-stats.json`, `-validation.json` (turn counts
against human relative-winding points) and `-mesh_rc.json` (each point's mesh
grid row and column, for the checks below). `run_all.sh` does both steps for
every segment.

## Checking turn counts against the CT

Two points on one line whose unwrapped angles around the umbilicus differ by
k full turns are claimed to be k windings apart. `lasagna_check.py` tests that
claim with lasagna, a CT-only 3D U-Net published by the Vesuvius Challenge
whose `cos` output runs through one period per winding. It samples `cos`
along the straight segment between the points (and four parallel copies),
and measures the periods between them from the unwrapped analytic-signal phase.

Counting bright layers or predicted surfaces does not work for this:
delamination, kollesis overlaps and phase-contrast fringes add layers without
adding windings (see villa's `SCROLL_ANATOMY.md`). Lasagna is trained to
estimate winding position instead.

```sh
S=~/vesuvius/data/PHercParis4/spiral
# counter on human relative-winding pairs (k = 1, 2, 3) and on our line pairs
uv run python lasagna_check.py --human $S/relative_windings.json --umbilicus $S/umbilicus.json \
    --pcl "WORK/*-inkwind-same_windings.json" --out WORK/lasagna-check.json
# variant chosen on human pairs only; expected vs observed for our pairs
uv run python lasagna_report.py WORK/lasagna-check.json --out WORK/lasagna-report.json
# controls on the same meshes: the fit's own k-turn claims from our start
# points (row twins) and from random radius-matched points (random twins)
uv run python fit_twins.py --out WORK/lasagna-twins.json
# picture cards (vertical CT cuts through both points) for a person to judge
uv run python pair_cards.py WORK/lasagna-check.json --source ours --which disagree --out CARDS
```

Data is read over HTTP from the Vesuvius Challenge open-data bucket and
cached under `~/vesuvius/cache` (`INKWIND_CACHE` to move it). In the villa
monorepo this reading would go through `vc_reader`.

Caveats: lasagna never saw the ink or the text, but the spiral fit can use
lasagna normals as a loss, so agreement is not fully independent of the fit.
Human annotators pick clearly readable places, so the counter's accuracy on
human pairs is an upper bound for arbitrary places; the twins give the
like-for-like baseline.

## Site

`build_site.py` builds the local progress page in `site/` from the outputs
above; serve it with `python3 -m http.server 6767 --bind 127.0.0.1` in `site/`.
