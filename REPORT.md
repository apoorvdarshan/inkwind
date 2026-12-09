# Text lines as winding constraints for PHerc. Paris. 4

*Draft. Numbers marked TBD are filled in from the final runs.*

## What this is

The open-problems page on winding annotations lists, under things not yet
tried, using readable text as same-winding evidence. A line of writing runs
along one continuous papyrus sheet. Where a line can be followed in an ink
render, the surface under it stays on one sheet, and where a line runs more
than once around the roll, it also says how many windings separate its
points.

`inkwind` turns the ink renders of the published spiral unrollings into that
evidence:

1. finds text lines in each stretch's flattened 2D ink render;
2. maps them onto the 2.4 µm mesh the render was made from;
3. writes them as VC3D point collections (`vc_pointcollections_json_version`
   1, `wind_a: null`, one stable UUID per line, coordinate frame declared)
   that a VC object store ingests as same-winding collections, which the
   spiral fit consumes as unattached strips;
4. checks every turn count the lines make against the CT with a counter that
   was itself measured on the human winding labels.

## Method

**Line detection** (`prototype_lines.py`). The ds8 ink render is reduced 4×.
A phase field of the text block's line rhythm (local line pitch from the
column's autocorrelation) gives a line-centre response; tracks follow its
ridges and are split wherever ink falls below 35% of the track's median for
half a line pitch, so a line never bridges the blank between two columns.

**Placement in 3D** (`export_pcl.py`). Track pixels map to the tifxyz grid
(20 full-resolution pixels per cell) and are interpolated bilinearly. Runs are
split at mesh holes and at implausible 3D steps. Some published meshes have
columns written as invalid on a continuous surface; runs of up to 10 such
cells inside a row are filled by linear interpolation when the 3D distance
across them matches the missing cells to 10% (see *Data issue* below).

**Checking against the CT** (`lasagna_check.py`, `lasagna_report.py`,
`fit_twins.py`). Counting bright layers or predicted surfaces between two
points does not count windings: delamination, kollesis overlaps and
phase-contrast fringes add layers without adding windings. Lasagna, the
Challenge's CT-only 3D U-Net, predicts a `cos` field with one period per
winding. Along the straight segment between two points (and four parallel
copies shifted by 58 µm), the counter unwraps the phase of the analytic signal
and takes the median of the five period counts.

- The counter variant was chosen on human relative-winding pairs only
  (same z slice, labels 1, 2 or 3 apart), before it was applied to our pairs.
- Our pairs: two points on one line whose unwrapped angles around the
  umbilicus differ by exactly k turns.
- Controls on the same meshes: *row twins* start at the same point and follow
  the mesh row for the same k turns (the fit's own claim without our line);
  *random twins* start at radius-matched random mesh points.

Caveat: lasagna never saw the ink or the text, but the spiral fit can use
lasagna normals as a loss, so agreement is not fully independent of the fit.

## Results

TBD: per generation (23 June and 1 July 2026): lines, length, points, human
pipeline check, X-ray agreement for our pairs, row twins, random twins.

## Where the unrolling goes wrong

TBD: pinch points (two windings of a fitted surface within 30 µm), ink depth
relative to the fit, flagged places with picture cards.

## Data issue found on the way

The published 2.4 µm tifxyz of `20260623143441-w038-045` has 71 stripes, each
exactly 8 columns (0.38 mm) wide, written as invalid. Across each stripe the
3D spacing equals 9 cell steps (median ratio 1.000, 5–95% range 0.96–1.03),
so the surface is continuous and only the vertices are missing. The ink
render is blank in the same columns, but the lines of writing on either side
line up (figure: amber = bridged columns). Bridging them restored 713,520
cells (3.2% of the grid) and reconnected lines that the stripes had cut; no
other June stretch has more than a few hundred such cells.

![Mesh stripes in w038-045, bridged columns in amber](docs/figures/mesh-stripes.jpg)

## Use

```sh
# ingest into a VC object store (frame and UUIDs are in the file)
vc_object_ingest --db store.vcobj --author NAME --point-collections SEG-inkwind-same_windings.json
```

## Limitations

- The 3D points come from the fitted surface, so a line is only as right as
  the fit along it; the text adds continuity evidence, not new positions.
- Outer windings rarely have a line that wraps a full turn, so most of the
  constraints there say "same winding" without a turn count to check.
- Human annotators label easy-to-read places, so the counter's accuracy on
  human pairs is an upper bound for arbitrary places.
