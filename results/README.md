# Results

Text-line winding constraints for PHerc. Paris. 4 (Scroll 1), from the two
published spiral unrollings, and the numbers behind REPORT.md. Regenerate with
`package_results.py` after `run_all.sh` and `run_checks.sh`.

| Path | What |
| --- | --- |
| `<gen>/constraints/<segment>-inkwind-same_windings.json` | The constraints: one VC3D point collection per text line (`vc_pointcollections_json_version` 1). Points are ordered along the line, `wind_a` is null (same winding), the frame is declared at the root (`volume_uuid` 20260411134726, `scale_factor` 0.25 = the 9.6 µm spiral-input frame), and each collection has a stable `uuid`. |
| `<gen>/lines/<segment>-inkwind-lines.json` | One row per line: points, 3D length, turns spanned, text strength, share near a mesh edge, and the X-ray (lasagna) check for lines that span a full turn. Use it to filter, e.g. keep lines whose X-ray pairs all agree. |
| `<gen>/summary.json` | Headline numbers of that generation: lines and points, the X-ray check of our pairs and of the controls, pinches. |
| `compare-0623-0701.json` | Per stretch: how much of one unrolling's traced text the other unrolling's surface still passes through (within 50 µm), and where it does not. |

`gen0623` is the unrolling of 23 June 2026 (`20260623…-wAAA-BBB` segments),
`gen0701` the one of 1 July 2026 (`20260701…`). Points of a generation lie on
that generation's 2.4 µm meshes.

Ingest one stretch into a VC object store:

```sh
vc_object_ingest --db store.vcobj --author NAME --point-collections <segment>-inkwind-same_windings.json
```

Data: derived from Vesuvius Challenge open data (CC BY-NC 4.0).
