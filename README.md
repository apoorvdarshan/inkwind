# inkwind

Turns readable text in Herculaneum scroll ink renders into winding constraints
for the Vesuvius Challenge spiral fit, and checks them against the CT.

A line of text is written along one continuous papyrus sheet. `inkwind` finds
text lines in a flattened ink-prediction image, maps them onto the segment's
3D mesh, and exports them as VC3D same-winding point collections. In inner
windings a line is longer than one turn, so each line also says how many
windings separate its points. Every such turn count is then checked against
the CT with a counter that was first measured on the human winding labels.

Run on both published spiral unrollings of PHerc. Paris. 4 (23 June and
1 July 2026, windings 10–129). Results and method: [REPORT.md](REPORT.md).
Browse the results: https://inkwind.apoorvdarshan.com

## Pipeline

```sh
uv sync                                    # numpy, scipy, numcodecs, tifffile, ...
uv run python fetch_gen.py 20260701 --gen gen0701   # ink ds8, surface render ds8, 2.4 um mesh per stretch
./run_all.sh gen0701                       # trace lines, place them in 3D, compare with human marks
./run_checks.sh gen0701                    # X-ray (lasagna) check, report, controls
```

Data goes to `~/vesuvius/data/PHercParis4/<gen>/`, outputs to
`~/vesuvius/work/<gen>/`; remote arrays are cached under `~/vesuvius/cache`
(`INKWIND_CACHE` to move it).

| Step | Script | Output per stretch |
| --- | --- | --- |
| Text lines in the ds8 ink render | `prototype_lines.py` | `SEG-tracks.json` |
| Lines in 3D, VC3D point collections | `export_pcl.py` | `SEG-inkwind-same_windings.json`, `-stats.json`, `-validation.json`, `-mesh_rc.json` |
| Turn counts vs lasagna, human pairs | `lasagna_check.py` | `lasagna-check.json` |
| Variant choice, expected vs observed | `lasagna_report.py` | `lasagna-report.json` |
| Controls on the same meshes | `fit_twins.py` | `lasagna-twins.json` |
| Two windings of a fit within 30 µm | `find_overlaps.py` | `SEG-overlaps.json` |
| Ink depth relative to the fit (3D ink) | `ink_depth.py`, `depth_map.py` | `SEG-ink_depth.npz` |
| Line points moved onto the inked layer (tried; did not help) | `snap_lines.py` | `SEG-inkwind-snapped-same_windings.json` |
| Share of points on papyrus (lasagna) | `on_papyrus.py` | printed |
| One row per line, for filtering | `line_table.py` | `SEG-inkwind-lines.json`, `lines-summary.json` |
| Clean CT disagreements worth an expert's look | `flagged_pairs.py` | `flagged-pairs.json` |
| Text kept between two unrollings | `compare_gens.py` | `compare-0623-0701.json` |
| Picture cards of checked pairs | `pair_cards.py` | PNGs and an index |
| CT slice through a pinch | `pinch_card.py` | PNG |
| Overview of a stretch | `overview_map.py` | JPEG |
| Report figures, results folder | `make_figures.py`, `package_results.py` | `docs/figures/`, `results/` |

## Output format

`SEG-inkwind-same_windings.json` is a `vc_pointcollections_json_version` 1
document. It declares its frame at the root,
`"coordinates": {"volume_uuid": "20260411134726", "scale_factor": 0.25}`
(stored XYZ = 2.4 µm volume voxels × 0.25, the spiral-input frame), and every
collection carries a stable `uuid` (uuid5 of segment and line name). Points
have `wind_a: null`, so a VC object store files them as same-winding
collections and the spiral fit uses them as unattached strips:

```sh
vc_object_ingest --db store.vcobj --author NAME --point-collections SEG-inkwind-same_windings.json
```

## Checking turn counts against the CT

Counting bright layers or predicted surfaces between two points does not
count windings: delamination, kollesis overlaps and phase-contrast fringes add
layers without adding windings (villa's `SCROLL_ANATOMY.md`). `lasagna_check.py`
uses lasagna's `cos` output instead, which runs through one period per
winding, and unwraps its phase along the segment between the points (and four
parallel copies). The variant is chosen on human relative-winding pairs only;
`fit_twins.py` scores the fit's own claims at the same places as controls.

Caveats: lasagna never saw the ink or the text, but the spiral fit can use
lasagna normals as a loss, so agreement is not fully independent of the fit.
Human annotators pick clearly readable places, so the counter's accuracy on
human pairs is an upper bound for arbitrary places; the twins are the
like-for-like baseline.

## Tests

```sh
uv run pytest -q tests
```

Gap bridging, the winding counter on synthetic layer profiles, helpers, and an
end-to-end export on a synthetic two-turn spiral mesh.

## Site

`build_site.py` builds the results page in `site/` for every fetched
generation (switch between them on the page). Locally, serve it with
`python3 -m http.server 6767 --bind 127.0.0.1` in `site/` (it then follows
running work); `wrangler deploy` publishes it to
https://inkwind.apoorvdarshan.com (Cloudflare, `wrangler.jsonc`).
`site/use/` is the how-to page (https://inkwind.apoorvdarshan.com/use/). Each
deploy first runs `make_sitemap.py`, which writes `site/sitemap.xml` (listed in
`site/robots.txt`) with each page's last-modified date.

## License

Code: MIT, see [LICENSE](LICENSE). The results in `results/` and the figures
in `docs/figures/` are derived from Vesuvius Challenge open data and stay
under its license, CC BY-NC 4.0.
