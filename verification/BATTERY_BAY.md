# PT3 battery bay design trial

23 December 2026 · **HOLD for manufacture and operation**

This separate trial addresses P74, P76, P78 and P91. It keeps the battery,
board and all other components at their [clearance-study](CLEARANCE.md)
positions. The original source models, production drawings, BOM, PCB and
firmware are unchanged. The trial changes support and retention geometry.
Do not infer battery compatibility, engagement, load capacity or latch function.

## Assembly result

The [scan](battery-bay/summary.json) completed all 3,240 pairs of 81 instances.
The [comparison](battery-bay/comparison.json) shows no new overlapping pairs.
The default trial removed the measured overlap of battery 3410 with both
2312 (664.37 mm³) and 2313 (1,176.19 mm³). The only remaining pair is the
populated 3320 board against the pack. The [raw 19 regions](battery-bay/regions.csv)
sum to 1,050.8952 mm³ and match the earlier scan. The J9 P2 check below
demonstrates that the reported sum omits a contact. No scan errors were
reported by the kernel for this pair.

## Editable geometry

The [nine dimensions](../profiles/battery-bay.json) control a new floor,
stepped cover bridge, window and projecting tab. The [CAD generator](../src/quiver/battery_bay.py)
builds the center shapes directly from YZ sketches. These shapes are
construction features within the finished bodies. They are not separate
items to manufacture. The outer shoulders still use the existing CAD.

The floor replaces the front 88 mm wide span of 2312 from Y = −140 mm
outward. The cover replaces the same central width of 2313. It includes
two new blind bores at the original locations. The wider window also cuts
the retained shoulders. The [first tab](battery-bay/rejected-tab.csv)
intersected battery solid 1 by 156.78 mm³. Its replacement has a 30.5 × 5.2 mm
opening immediately behind the crossbar, leaving two nominal 2.75 mm side
webs at the 36 mm default width. This substantially changes the original
projection and its recess. Supplier drawings and positive confirmation
of the intended latch motion are needed.

The two complete trial bodies and both center shapes were reimported from
BREP and STEP. Each was one valid solid. The [model record](battery-bay/models.csv)
tracks the volumes and export hashes. The generator verifies each complete
bore against the corresponding source rim positions, radius and depth.
The 10 mount bores and six cover bores remain. The three short insert
candidates in 2312 remain unresolved. STEP headers can change on export.

## Fit and contact checks

The [four bolt positions](battery-bay/mates.csv) retain their reference
offsets. The largest axis mismatch is 0.00044 mm. Coplanar face intersection
near each upper bore remains 41.01 mm². The two lower interfaces drop from
about 323.31 to 286.01 mm² each, a reduction of 11.54%. This is shared
geometric area. Contact pressure, clamp stiffness, local stress and actual
board support still need investigation.

The [sweep](battery-bay/sweep.csv) checked 19 settings against 21 battery
solids for each print, giving 798 solid pairs. Bounding boxes exclude
separated pairs. Candidate pairs use a solid intersection. Each limit
changes only one dimension. Six settings produced overlap at reported
precision. The input ranges have no manufacturing tolerance basis.

| Change from nominal | Affected prints | Battery solid |
| --- | --- | --- |
| Opening width 92 mm | 2312 and 2313 | 18 |
| Opening back Y −149 mm | 2312 and 2313 | 18 |
| Floor 3 mm | 2312 | 18 |
| Opening top Z 10 mm | 2313 | 18 |
| Tab width 46 mm | 2313 | 1 |
| Tab base Z 15 mm | 2313 | 17 |

At the default settings the [six distance checks](battery-bay/gaps.csv)
include 0.595 mm from the cover to solid 1, about 0.150 mm from each print
to solid 17, and 0.502 mm to solid 18. These are nominal distances for
specific solid pairs. No insertion path, wear or process allowance is included.
The [section overlay](battery-bay/sections.json) uses X = 9.25 mm, with
sampled curves and a single plane. Intersections elsewhere can be invisible.

## Board contact missed by the standard scan

The [12 contact columns](battery-bay/contacts.csv) match the mean plotted X
of each ten-hole group on J9 and J10 within 0.017 mm. This associates
positions geometrically. Electrical identity and connector revision require
independent confirmation. Nine points per column use the protrusion's
center X and every combination of Y = −156, −159, −161 and Z = −3, −5, −7 mm.
Each column contains points classified inside both the connector and pack
case. The standard Boolean reports only 11 connector columns.

In particular, J9 P2 returns zero with an unsplit intersection. A separate
[partition check](battery-bay/split.json) confirms a 0.4 mm cube centered at
(−25.7, −159, −5) mm lies inside both board solid 166 and pack solid 17.
Two and three disjoint Y slices reproduce the same 84.5145 mm³ of connector
geometry but return about 79.98 and 78.91 mm³ of overlap respectively.
This confirms a missed contact. The exact volume is numerically unstable.
Do not add either estimate to the raw assembly sum or treat the standard
region count as exhaustive. The pack may use simplified mating geometry.
Obtain the exact pack, connector and guide drawings before revising 3320.

## Reproduce

Run from the project root in the CAD environment. Use new output paths.
The first two commands work without an existing assembly export.

```sh
python -m quiver.bay_editor --output build/bay-editor.html
python -m quiver.battery_bay --parts-only --output build/bay-models
```

Open the editor, choose a measured case or enter dimensions and save
the JSON. Add `--recipe path/to/battery-bay.json` to either model command
or the sweep to evaluate edits. The editor displays only the recorded
measurements for exact matches. The full command needs the clearance-study
reference directory, including its profile, manifest and models. In the
previous engineering desk ZIP, use the extracted `reference` folder.

```sh
python -m quiver.battery_bay "$RUN" --jobs 8 --output build/bay-assembly
python -m quiver.bay_study "$RUN" --jobs 8 --output build/bay-sweep
python -m quiver.bay_editor --sections-from "$RUN" --output build/bay-section.json
python -m quiver.bay_contacts "$RUN" --output build/bay-contacts.csv
python -m quiver.bay_contacts "$RUN" --split --output build/bay-split.json
python -m pytest -q src/tests/test_battery_bay.py
```

The full assembly command returns 1 for the recorded overlap. Check the
summary and comparison alongside the contact evidence. For an optional
browser round trip, use the [browser installation](OFFLINE.md#automated-desktop-regression)
and run `node verification/bay-check.mjs build/bay-editor.html build/bay-browser build/browser-test`.
