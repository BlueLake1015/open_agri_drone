# Quiver PT3 frame and battery bay

**HOLD for manufacture and operation.** This is a linear comparison of four
designs on the same simulated supports. The aircraft has no measured joint
stiffness, validated materials or service loads in this study. The pack,
motors, harness, populated electronics and agricultural equipment are absent
from the mechanical and thermal models. They contribute no mass or stiffness.
The separate CAD scan includes the modeled pack and populated board.

## What changed

| Model in the results | Printed mount and cover | Bare board |
| --- | --- | --- |
| original | Clearance-study reference | Original 3320 |
| bay | [First bay revision](BATTERY_BAY.md) | Original 3320 |
| trial | First bay revision | [Two corner cuts](BATTERY_EDGE.md) |
| reinforced | [Thicker trial](../profiles/battery-stiffness.json) | Two corner cuts |

The thicker trial increases the mount floor from 2 to 2.4 mm and the cover
tab from 36 × 3.5 to 40 × 4 mm. The opening, fastener pattern and remaining
recipe values stay fixed. The printed shoulders still use the original CAD.
Both revisions have the same [four seat areas](structural/mates.csv).
The two lower seats retain about 286 mm² each, down from 323 mm² on the
reference. The geometry does not resolve insert length, tightening, bearing
pressure, latch travel or retention.

## Which changes are distinguishable?

Keep the thicker prints experimental. The last mesh refinement changed
the thicker floor and tab displacements more than the design change did.
On all three meshes both print revisions were more flexible than the
reference under the two local probes. The reference itself intersects the
pack and cannot serve as a drop-in alternative.

The table reports vertical displacement in mm/N on the finest tested mesh,
using the nominal joint settings. The last column compares the thicker
trial with itself on the intermediate mesh.

| Load | Reference | Bay | Edge trial | Thicker | Last refinement |
| --- | ---: | ---: | ---: | ---: | ---: |
| Floor | 0.3317 | 0.4581 | 0.4581 | 0.4503 | +10.24% |
| Tab | 1.4885 | 2.8391 | 2.8391 | 2.7755 | +20.72% |
| Left guide bore | 0.5075 | 0.5087 | 0.5088 | 0.5088 | +0.13% |
| Right guide bore | 0.4939 | 0.4951 | 0.4953 | 0.4952 | +0.13% |
| All four arm tips | 1.6923 | 1.6923 | 1.6923 | 1.6923 | −0.18% |
| Front right arm tip | 5.3656 | 5.3656 | 5.3656 | 5.3656 | −0.21% |

The thicker prints reduced predicted floor and tab motion by 1.71% and
2.24% relative to the edge trial. The local solid results remain sensitive
to element size. The next numerical check should use higher-order elements
through the thin walls and independently refine the contact surfaces.
The similar arm responses reflect the three-point vertical attachment of
the unloaded battery assembly, which permits rigid plane motion. No
conclusion about installed battery stiffness follows from this fixture.

The [216 cases](structural/response.csv) combine four configurations, three
[mesh levels](structural/meshes.csv), three joint settings and six loads.
The largest unit-force imbalance was below 2 × 10⁻⁸ N. The heat imbalance
was below 2 × 10⁻¹⁰ W. Separate checks reproduce the arm root moments
for equal and asymmetric loading. Equilibrium alone cannot establish
mesh convergence or physical accuracy.

## Fit and manufacturing variation

The thicker prints clear all 21 pack solids in their nominal pose. The
[closest measured gap](structural/gaps.csv) to the case is 0.14985 mm.
The floor has 0.45002 mm to the plug, down from 0.50182 mm. The
[one-variable study](structural/sweep.csv) evaluates 19 settings including
the nominal recipe and both limits of each of nine parameters. Six limit
settings introduce clashes. It tests the two prints against the pack only.

The [complete assembly scan](structural/summary.json) evaluates 3,240 pairs
among 81 instances. [One pair remains](structural/comparison.json), the
populated 3320 against 3410. The independent [connector review](BATTERY_EDGE.md)
found intersections involving both guides and all twelve columns, including
a contact at J9 P2 missed by the standard scan. The connector geometry has
not changed. Obtain the mating drawings for the exact pack and guide revision.

The [editable substrate](../profiles/3320-substrate.json) contains 27 outline
segments and 161 openings. The independent builder adds two chords from
the corner dimensions. Both solids [matched the corresponding KiCad exports](structural/check.json)
after a STEP round trip and comparison of bounds, openings and volume
differences in both directions. The sketch is a mechanical derivative.
Edits do not update the KiCad routing, pads, drill files or populated model.
The assembly scan and solver use the KiCad exports.

The [49 poses](structural/poses.csv) apply yaw about the board mounting
hole at (0, −64) mm, then translate along three axes. Each row below uses
every sign combination for the indicated magnitude in mm and degrees.

| Magnitude | Poses with positive plug overlap | Smallest gap (mm) | Largest mounting-axis offset (mm) |
| ---: | ---: | ---: | ---: |
| 0 | 0 of 1 | 0.08033 | 0.10000 |
| 0.025 | 0 of 16 | 0.03396 | 0.16231 |
| 0.05 | 1 of 16 | 0 | 0.23132 |
| 0.1 | 5 of 16 | 0 | 0.37457 |

For example, (+0.05, −0.05, −0.05) mm and +0.05° give a small positive
intersection of about 0.000046 mm³. Nominal board holes are already
0.10 mm from the three mount axes in Y. Fastener fit may restrict the
sampled movements. No probability distribution, acceptable offset or process
capability is inferred. This check covers the substrate against plug solid
18 only. The right routed via has just 0.02356 mm above the board's edge
clearance rule in the earlier [copper review](battery-edge/sweep.csv).

## Model boundaries

* The [part solver](../src/quiver/structural_parts.py) meshes three perforated
  plates and the bare PCB as Morley bending elements, and both prints as
  linear tetrahedra. It retains mean displacement around each selected
  circular rim with length weighting. Two 13 × 5 probe grids sample the
  floor underside (60 × 6 mm) and tab underside (24 × 2.5 mm). The J9
  and J10 loads use the nearby 4 mm guide bores. They do not model bearing
  or solder stress in the connectors.
* Each condensed shape minimizes elastic energy for imposed interface
  displacements. The solid model removes two horizontal translations and
  yaw, leaving vertical translation and both tilts free. The solver checks
  constraint residuals, reciprocity, work and rigid-plane motion.
* The [frame model](../src/quiver/structural_frame.py) uses 46 rivet
  locations on five tubes, rigid connector planes at 48 arm holes and 16
  landing adapter holes, ten battery mounting links and four supports.
  The connectors transmit moments through vertical forces at the real
  hole spacing. The beam and wall sections use ideal unperforated boxes
  between rivets. The 360 mm arm tubes each use four bending elements.
  Landing legs use axial and XZ bending from adapter to joint center,
  including the 20 mm joint offset. Horizontal motion is restrained at
  the adapters. Skids bend between sleeve centers at Y = ±217 mm.
  Rotational springs approximate torsion. Supports can carry tension.
  This omits lift-off, slip, clamping friction, detailed hinge geometry,
  plate membrane action and composite coupling.
* The [fixture inputs](structural/inputs.json) record assumptions in mm,
  MPa, kg/m³ and W/(m·K). Each mechanical case applies 1 N total in Z.
  The all-arms case splits it equally. A separate steady conduction solve
  injects 1 W at the same sites and sinks heat at the supports. All
  mechanical links and supports scale together from 100 to 10,000 N/mm.
  Thermal links scale separately from 0.005 to 0.5 W/K. Insulated free
  surfaces, idealized contacts and omission of copper and airflow make
  K/W a comparison of paths only.
* The [three Ritz modes](structural/modes.csv) use the static interface
  shapes, consistent member mass and nodal plate translations. Internal
  modes and rotational inertia of the plate thickness are omitted.
  The [link transfers](structural/links.csv) use the nominal joint settings.
  A positive value acts from the first site toward the second under the
  solver's sign convention. Four support reactions sum to the unit input.
* [Equivalent stresses](structural/stress.csv) are evaluated at the plate
  surface or per solid element. RMS and power means of orders 3 and 5 use
  area or volume weighting for a proportional zero-to-unit cycle. Higher
  powers emphasize local stress. No material fatigue exponent was fitted.
  The [member estimates](structural/members.csv) separate axial and
  bending contributions. Local stresses at constrained rims can be mesh
  sensitive. Life calculations still require measured time histories
  and matched stress-life data.

## Reproduce

From the checkout, verify the recorded study and open the standalone HTML.

```sh
python -m quiver.structural_review --output build/frame-review.html
python -m pytest -q src/tests/test_structural.py
```

For a fresh solve, install the optional FEA packages and use fresh output
paths. Set RUN to the clearance-study reference folder. Follow the
[board reproduction](BATTERY_EDGE.md#reproduction) to create the two
KiCad exports under build/3320-board and the earlier print trial under
build/3320-assembly. The first command below that runs an assembly scan
returns 1 for the remaining interference. Check its summary and comparison.

```sh
python -m pip install -e './src[fea]' -c src/constraints.txt
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m quiver.battery_edge_fit "$RUN" build/3320-board --recipe profiles/battery-stiffness.json --output build/thicker --jobs 8
python -m quiver.bay_study "$RUN" --recipe profiles/battery-stiffness.json --output build/thicker-gaps --jobs 4
python -m quiver.structural "$RUN" build/3320-assembly build/3320-board --reinforced build/thicker --output build/frame-data
python -m quiver.substrate_study --board build/3320-board --pack "$RUN/models/3410_battery.binbrep" --mount build/thicker/models/2312-trial.brep --output build/bare-board
cp build/bare-board/poses.csv build/frame-data/
python -m quiver.structural_review --data build/frame-data --output build/comparison.html
```

For mechanical edits alone, run `python -m quiver.substrate_study --recipe profiles/3320-substrate.json --output build/sketch`.
This requires no imported board. The STEP and BREP exports use assembly
coordinates. For material or stiffness experiments use the solver's
`--profile` with a copy of [structural.json](../profiles/structural.json).
The fixed comparison page expects all four versions and the original
fixture settings. Custom runs produce separate CSVs. The optional
[browser regression](OFFLINE.md#automated-desktop-regression) runs with
`node verification/structural-check.mjs build/frame-review.html build/frame-browser build/browser-test`.
