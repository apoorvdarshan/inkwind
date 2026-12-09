# Text lines as winding constraints for PHerc. Paris. 4

## Summary

The winding-annotations page lists, under *things we have not tried*, using
readable text as same-winding evidence. A line of writing runs along one
continuous papyrus sheet: where a line can be followed in an ink render, the
surface under it stays on one sheet, and where it runs more than once around
the roll it also fixes how many windings separate its points.

`inkwind` turns the ink renders of both published spiral unrollings of
PHerc. Paris. 4 into that evidence, as point collections a VC object store
ingests directly, and checks every turn count the lines make against the CT.

| | Unrolling of 23 June 2026 | Unrolling of 1 July 2026 |
| --- | --- | --- |
| Stretches with text | 26 of 27 | 27 of 28 |
| Text lines traced | 1,660 (63.0 m) | 2,252 (82.7 m) |
| Point collections / points | 1,676 / 39,160 | 2,271 / 51,564 |
| Lines wrapping at least one full turn | 186 | 229 |
| Turn counts checked against the CT | 475 pairs on 186 lines | 612 pairs on 229 lines |
| CT model agrees with our turn counts | **82.1%** (95% CI 78.3–85.7) | **75.8%** (95% CI 70.5–80.4) |
| CT model agrees with the unrolling's own claims from the same points | 83.1% (389 of 468) | 80.4% (491 of 611) |
| CT model agrees with the unrolling's own claims, random places | 90.3% (1,287 of 1,425) | 86.2% (1,582 of 1,836) |

For scale: the Challenge's published same-winding set has 154 collections
with 5,413 points placed by hand; each unrolling here gives about 7 to 10 times
as many, placed automatically.

The CT model (Lasagna's layer phase) itself matches 92.6% of 3,926
human-labelled pairs (96.4% for neighbouring windings). On the June unrolling
our lines agree with it as often as the unrolling's own claims from the same
start points (81.8% vs 83.1% on 468 matched pairs, paired test p = 0.61): the
text lines add no errors of their own, and where the CT model disagrees, the
unrolling underneath disagrees too. On the July unrolling they agree a little
less often (75.8% vs 80.4%, p = 0.03). July's stretches reach further up and
down the scroll than June's, and both numbers are low in those added regions
(54% and 62% on 96 pairs); over the height June also covers, the difference
is 79.8% vs 83.7% (p = 0.08). Over that same height, the July unrolling's own
claims at random places agree as often as June's (90.4% vs 90.3%).

![Text lines traced on an ink render (red), June unrolling, windings 38–45](docs/figures/traced-lines.jpg)

## Method

**Line detection** (`prototype_lines.py`). The ds8 ink render is reduced 4×.
A phase field of the text block's line rhythm gives a line-centre response;
tracks follow its ridges and are split wherever ink falls below 35% of the
track's median for half a line pitch, so a line never bridges the blank
between two columns.

**Placement in 3D** (`export_pcl.py`). Track pixels map to the stretch's
2.4 µm tifxyz grid (20 full-resolution pixels per cell) and are interpolated
bilinearly. Strips are split at mesh holes and at implausible 3D steps. Runs
of up to 10 invalid cells inside a row are bridged when the 3D distance across
them matches the missing cells to 10% (see *Data issue*).

**Output** (`results/<gen>/constraints/`). One `vc_pointcollections_json_version`
1 document per stretch, one collection per line, points ordered along the
line with `wind_a: null`. The frame is declared at the root
(`"coordinates": {"volume_uuid": "20260411134726", "scale_factor": 0.25}`, the
9.6 µm spiral-input frame) and each collection carries a stable uuid5, so
`vc_object_ingest --point-collections` takes the files as they are and files
them as same-winding collections, which the spiral fit uses as unattached
strips. `results/<gen>/lines/` has one row per line (turns spanned, text
strength, CT check) for filtering.

**Checking turn counts against the CT** (`lasagna_check.py`,
`lasagna_report.py`, `fit_twins.py`). Counting bright layers or predicted
surfaces between two points does not count windings: delamination, kollesis
overlaps and phase-contrast fringes add layers without adding windings
(villa's `SCROLL_ANATOMY.md`); a first version of this check that counted
predicted recto surfaces failed its own two-winding control a third of the
time. Lasagna, the Challenge's CT-only 3D U-Net, predicts a `cos` field with
one period per winding. Along the straight segment between two points and
four parallel copies 58 µm away, the counter unwraps the phase of the analytic
signal and takes the median of the five period counts.

- The counter variant was chosen on human relative-winding pairs only (same
  z slice, labels 1, 2 or 3 apart) before it was applied to our pairs.
- Our pairs: two points on one line whose unwrapped angles around the
  umbilicus differ by exactly k turns.
- Controls on the same meshes: *row twins* start at the same point and follow
  the mesh row for the same k turns (the unrolling's own claim without our
  line); *random twins* start at radius-matched random mesh points.

Caveat: lasagna never saw the ink or the text, but the spiral fit can use
lasagna normals as a loss, so agreement is not fully independent of the fit.

![CT model agreement, both unrollings](docs/figures/xray-check.png)

## What the CT check shows

| CT model vs | June 23 | July 1 |
| --- | --- | --- |
| Human pairs, 1 winding apart | 96.4% (1,463 of 1,518) | same pairs |
| Human pairs, 2 apart | 91.8% (1,189 of 1,295) | same pairs |
| Human pairs, 3 apart | 88.5% (985 of 1,113) | same pairs |
| Our pairs, 1 turn apart | 82.2% (359 of 437) | 77.0% (429 of 557) |
| Our pairs, 2 turns apart | 81.6% (31 of 38) | 64.8% (35 of 54) |

Human annotators label places where the layers are easy to read, so their
pairs are an upper bound for the counter: weighted to where our pairs lie,
human-quality pairs would score 97%. The like-for-like baseline is the row
twin, which starts at the same point on the same mesh. Most disagreements
have an end in the gap between two layers (the fitted surface sits on a
layer's face) or a long slanted path. Three June pairs and four July pairs
have both ends on papyrus and the count off by exactly one winding, all in
windings 10–27, in folded or crushed papyrus near the core; they are flagged
for an expert rather than called errors.

Each check can be judged by eye: `pair_cards.py` cuts the raw CT through both
points, stood on end so the layers run up and down, with one line per winding
of the model's count.

| | |
| --- | --- |
| ![Agrees](docs/figures/cards/gen0623-ours-agree-000.jpg) | ![Flagged](docs/figures/cards/gen0623-ours-flagged-001.jpg) |
| A line one turn long; the model counts one winding between its ends. | Flagged: the model counts two windings where the line says one. |

**Snapping points onto the 3D ink** (`ink_depth.py`, `snap_lines.py`) was
tried and did not help: moving line points along the normal onto the
volumetric ink prediction (median move 14 µm) lowered the share of points on
papyrus (85.5% to 83.7%) and the CT agreement (83.9% to 80.4%) in windings
10–27. The fitted surface already sits on the written layer as closely as
the 3D ink model can place it.

## Where the unrollings go wrong

**Pinches** (`find_overlaps.py`). Two windings of a correct unrolling are at
least a papyrus thickness apart (about 100 µm or more). Both unrollings have
places where two windings come within 30 µm, on 0.37% (June) and 0.35%
(July, over the same height) of the surface; July's taller stretches add more
in the regions June does not cover (0.49% over July's full height). Pinching
rises steeply in the outermost windings (1–5% of the surface in windings
124–129). A horizontal CT slice through the largest June pinch in windings
38–45 shows both windings on the same layer:

![Two windings of the June unrolling on one papyrus layer](docs/figures/pinch-slice.jpg)

![Share of the surface pinched, per stretch](docs/figures/pinches.png)

**Text kept between unrollings** (`compare_gens.py`). For every point of one
unrolling's text lines, does the other unrolling's surface pass within 50 µm
(the renders of both then show the same letters)? Points within 0.6 mm of a
mesh edge, and points outside the other unrolling's stretch altogether, are
left out.

| Windings | June text on the July surface | July text on the June surface |
| --- | --- | --- |
| 10–63 | 95.5% of 13,965 points | 94.5% of 15,418 |
| 64–123 | 83.1% of 24,447 | 83.2% of 27,671 |
| 124–129 | 39.5% of 615 | 44.8% of 574 |
| all | 86.8% of 39,027 | 86.7% of 43,663 |

The two unrollings put their surface on the same written sheet almost
everywhere in the inner windings (typical offset 3–12 µm), part ways for a
sixth of the text in the middle and outer windings (10–31 µm), and disagree on
most of it in the outermost windings (52–99 µm). Where they part, at least one
of them is on the wrong sheet or off the papyrus; `results/compare-0623-0701.json`
lists the 1,070 places with their position in both renders, for review in
VC3D.

![Text kept between the two unrollings, per stretch](docs/figures/text-kept.png)

## Data issue found on the way

The published 2.4 µm tifxyz of `20260623143441-w038-045` has 71 stripes, each
exactly 8 columns (0.38 mm) wide, written as invalid. Across each stripe the
3D spacing equals 9 cell steps (median ratio 1.000, 5–95% range 0.96–1.03),
so the surface is continuous and only the vertices are missing. The ink
render is blank in the same columns, but the lines of writing on either side
line up (amber = bridged columns). Bridging them restored 713,520 cells (3.2%
of the grid) and reconnected the lines the stripes had cut: the stretch's
pairs checkable against the CT went from 30 to 75, and their agreement from
63% to 79%, so the stretch's earlier low score was partly this artifact. No
other stretch of either unrolling has more than a few thousand invalid cells
to bridge, and the July mesh of the same stretch is clean.

![Mesh stripes in w038-045, bridged columns in amber](docs/figures/mesh-stripes.jpg)

## Use

```sh
# a stretch's constraints into a VC object store (frame and uuids are in the file)
vc_object_ingest --db store.vcobj --author NAME --point-collections results/gen0701/constraints/SEGMENT-inkwind-same_windings.json
```

Reproduce everything from the open data: see [README.md](README.md)
(`fetch_gen.py`, `run_all.sh`, `run_checks.sh`, `compare_gens.py`,
`find_overlaps.py`, `make_figures.py`); `uv run pytest -q tests` runs the
tests.

## Limitations

- The 3D points come from the fitted surface, so a line is only as right as
  the unrolling under it; the text adds continuity evidence, not new
  positions. Its value to a fit is in keeping text-backed sheet continuity
  when the fit is re-run, and in the turn counts of lines that wrap.
- Outer windings rarely have a line that wraps a full turn, so most
  constraints there say "same winding" without a turn count that the CT
  check can test.
- The CT counter is itself a model: 96% on easy human pairs, lower in folded
  and compressed papyrus, and the spiral fit can use lasagna normals.
- Not yet tested inside an actual spiral fit run (that needs an NVIDIA GPU).
