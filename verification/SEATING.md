# PT3 seating and wiring review

22 December 2026 · [Independent F9P profile](../profiles/seating-review/profile.yaml) · **Fabrication remains on hold**

## What changed in CAD

The [previous assembly](integrated-review/summary.json) had 22 overlapping pairs.
The new [scan](seating-review/summary.json) has **13 overlapping pairs in 34 regions**.
It evaluated all 3,240 pairs of 81 instances. Bounding boxes separated 3,042 pairs,
198 required solid comparisons and none were incomplete. The volume threshold is unchanged.

The optional registration step translates seven components along the normals
of their [mating faces](seating-review/seating.csv). It checks the face areas,
counts, orientations and initial coordinates. The 0.0001 mm limit bounds a CAD
rounding correction. It is not a manufacturing tolerance. No stock dimensions,
contact surfaces or vendor files changed. The profile inherits the unverified
converter lead length and earlier vendor repairs from the combined review.

| Interface | Translation in the assembly frame | Result |
| --- | --- | --- |
| Two hinges, 2420 | Y +0.000050 mm | Four shell or cap overlap pairs cleared. All [eight axes](seating-review/hinges.csv) match the 18 × 18 mm patterns. |
| Four propeller hubs, 3112 and 3122 | Z +0.00004657 mm | Four motor-to-hub overlap pairs cleared. |
| Radar, 3290 | Y +0.00004115 mm, Z +0.00005024 mm | The five regions in the 2321 mount pair cleared. |

The full scan used the previous assembly's binary CAD solids and reapplied the
new translations. A fresh source build independently reproduced the plane
measurements and produced the viewer. Two parallel evaluations agreed on all
pair classifications. The battery board overlap differed by 0.000025 mm³
between evaluations, consistent with numerical variation. The stored result
uses eight workers. No physical clearance or joint preload follows from face
coincidence.

### Remaining [contacts](seating-review/regions.csv)

| Pair group | Pairs | Regions | Evidence still needed |
| --- | ---: | ---: | --- |
| Battery with mount, cover and board | 3 | 23 | Exact case and mating connector drawings with a common installation datum |
| Arm tube and motor | 4 | 4 | The [axial sections](seating-review/arms.csv) show a rounded transition with 0.3 mm minor radius in every intersection. Confirm the socket revision and tube end profile. |
| Arm connector and battery cover | 2 | 2 | Connector revision and cover seating |
| Beams and main board mount | 2 | 2 | Confirm the two embedded hardware bodies, engagement and beam details |
| Battery board and mount | 1 | 2 | Model stack and tolerances at the two guide bodies |
| Battery cover and main enclosure | 1 | 1 | Review the edge contact before dismissing the small volume |

## Wiring and part identity

The [terminal check](harness-terminals.csv) covers 17 Phoenix plug entries.
Phoenix Contact lists 20–24 AWG and a nominal 6 mm strip for
[1704857](https://www.phoenixcontact.com/en-mx/products/pcb-connector-ptsm-05-4-p-25-wh-1704857),
[1704858](https://www.phoenixcontact.com/en-pc/products/printed-circuit-board-connector-ptsm-05-5-p-25-wh-1704858)
and [1704859](https://www.phoenixcontact.com/en-mx/products/pcb-connector-ptsm-05-6-p-25-wh-1704859).
The conditional exception for a larger metric conductor has different preparation
and rating conditions. The guide does not establish those conditions.

- HAR-0001 specifies 18 AWG. HAR-0012 through HAR-0014 specify 26 AWG. These
  seven plug entries fall outside the documented AWG range. The
  [Molex 79758-1149 record](https://www.molex.com/en-us/products/part-detail/0797581149)
  confirms a 26 AWG lead with two female contacts. Check both terminations
  and the shared contacts. No replacement wire or alternate termination is approved.
- HAR-0015 and HAR-0017 have unspecified gauges. The other eight plug entries
  match the nominal text only. Kitting, contact loading, insulation, shared
  conductors and continuity remain separate reviews. The six harness IDs
  requiring attention overlap the existing 21 documentation flags.

## Mass and print sensitivity

The [hinge table](https://www.tme.eu/Document/9e77e383985ebeecb8b7272db6320f69/GN237-ZD.pdf#page=2)
lists 19 g for GN 237-ZD-30-30-A-SW. Two hinges add 38 g. The
[centroid and inertia](seating-review/mass.json) cover only the 30 individually
modeled masses totaling 14.104 kg. Adding the [supplier sets](seating-review/budget.json)
gives 17.286 kg across 39 instances and leaves 42 instances outside that subtotal.

The [separate print study](seating-review/printing.json) samples 11 verified
STL files representing 13 printed bodies. It estimates the interior with a
rectangular erosion along export axes, then applies the estimated fraction
to the CAD volume. Six wall loops appear in the manufacturing guide. The study
assumes a 2.4 mm wall, 0.8 mm skin, 20% core fill and 1.25 g/cm³ material density.
These are screening inputs. They do not specify a print process or represent
measured PETG-CF properties. The grid sizes are 0.4 and 0.2 mm. The largest
relative mass change was 1.28%. This measures grid sensitivity only.

The finer estimate adds 1.263 kg to the grouped subtotal, giving **18.549 kg**
in the default scenario. Fully solid prints would add 1.529 kg. These totals
exclude unmodeled items and the hardware embedded in 2311. The viewer omits
a complete supplier group when an individual member is overridden and skips
print estimates with separate unit masses. Only unit overrides are exported.
One 0.20022 mm² battery spline face required a sampled display patch. Its
pre-quantization area was within 1% of the source. Use the independent solid
results to review contact geometry.

## Firmware documentation

The [parameter audit](seating-review/parameters.json) compares all four archived
parameter files to the pinned ArduCopter documentation. The source parser
reported 5,694 names. All 285 entries were recognized. All eight subsets of
the optional files were checked against the base. No optional files assigned
conflicting values to the same name. The combined set has 280 unique names.

Four entries fall outside documented ranges, nine differ from listed examples
or options and one selects an undocumented bit. A list can be illustrative,
and source documentation can include features absent from a given build.
Review the differences against the exact target before adoption. No archived
parameters were changed or sent to a controller.

## Repeat the checks

Use the [workspace environment](../START_HERE.md). The optional worker pool
uses temporary binary BREP files. Use fewer workers on memory-constrained hosts.
The following commands are independent. Each returns 1 for the recorded open
findings. The standard CAD tests also exercise single-process and parallel scans.

```sh
python -m quiver.variant build seating-review --interference --jobs 8 --viewer --joints --print-budget
python -m quiver.variant build seating-review --boards --board-fit --cli kicad-cli
python -m quiver.parameter_review --python build/param-env/bin/python --output build/parameter-review.json
```

For the last command, first verify or fetch the [source checkout](firmware-build/README.md)
and prepare an isolated parser environment. Choose a new output file on each run.

```sh
python -m venv build/param-env
build/param-env/bin/python -m pip install -r verification/firmware-build/requirements.txt
```

To vary material assumptions independently, use `python -m quiver.print_budget
--help` and the selected run's geometry directory. The [open queue](OPEN_ITEMS.md)
lists the engineering inputs still missing.
