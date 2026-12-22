# PT3 interface study

22 December 2026 · [Open work](OPEN_ITEMS.md) · [Validation plan](VALIDATION.md)

**HOLD for manufacture and operation.** The interface study is a separate
F9P design profile. It keeps the earlier seating corrections, vendor geometry
repairs, spacer alignment and assumed converter lead ends. It does not change
the reference geometry, archived flight configuration or active PCB layout.

## Mechanical evidence

The [complete scan](interface-study/summary.json) compared all 3,240 pairs
of 81 instances. It found **nine overlapping pairs in 30 regions**, down
from thirteen pairs in 34 regions. The bounding boxes separated 3,042
pairs, 198 needed detailed checks and none were incomplete. All four
removed pairs are arm-to-motor interfaces. No new overlap pair appeared.

| Remaining interface | Pairs | Regions |
| --- | ---: | ---: |
| Battery with board, mount and cover | 3 | 23 |
| Board guide bodies with mount | 1 | 2 |
| Main board mount screw flanges with beams | 2 | 2 |
| Arm connectors with battery cover | 2 | 2 |
| Battery cover with enclosure | 1 | 1 |

The [pair table](interface-study/pairs.csv) and [region coordinates](interface-study/regions.csv)
refer to the simplified assembly. The independent main PCB study below uses
the full 3310 STEP.

The [four arm comparisons](interface-study/arms.csv) show zero calculated
overlap with the modeled motor sockets. This trial registers the outer end
against the socket stop, removing a 0.00001886 mm axial rounding error,
and uses a 0.35 mm outer chamfer. The original tube is square-ended. The
trial changes two quantities together. It does not establish a machining
allowance, permitted reduction in wall thickness or physical joint strength.

The [battery contact trace](interface-study/battery-contacts.csv) maps all
23 pack contacts and the two board-to-mount contacts to original STEP solid
indices. The board contains 229 solids before the existing filter and 173
afterward. Of the 19 intersections between board and battery, two involve
the substrate, eleven involve the two connectors and six involve the guides.
The guides also account for both mount contacts. The repaired case and
connector regions map to original battery solids 18 and 19.

The [modified guide product ID](interface-study/guide-ids.json) is
[Molex 46437-9306](https://www.molex.com/en-us/products/part-detail/464379306).
The assembly guide cites a [46437-9301 donor](https://www.molex.com/en-us/products/part-detail/464379301).
The two modeled main modules are 46437-9206. The adjustment label cannot
establish interchangeability. Confirm the exact donor, pack SKU, installed
connector, plating and finished holes before changing the board or case.

The [Step 12 coordinates](interface-study/step12.csv) show four switch
posts on 3310 and four distinct 2.6 mm openings on 3330. Each board uses
its own KiCad origin, positive Y down. The carrier openings form a 37.5 mm
square. The upstream instructions imply eight locations while the BOM has
four FAST-015 screws. Check thread lengths and whether any screws are supplied
in a kit. No extra screws were added to the master BOM.

The [clearance sweep](interface-study/margins.csv) applies independent,
adverse per-side shifts of 0.05, 0.10 and 0.25 mm to 17 nominal comparisons.
Each interval is the nominal value plus or minus twice the assumed shift.
The screw flange radius exceeds the available distance by about 0.303 mm
at two locations. The hinge comparison is only a difference between two
bore radii. These are sensitivity cases, with no acceptance tolerances assigned.

## Configurable geometry and mass

The tenth sketch edits the four 2341 beacon plate posts. The deck, two
inclined tabs and slots retain the reference geometry. Each edited post
requires a complete base on the deck. Diameter, depth, position and volume
are checked after a BREP round trip. A STEP round trip changed the calculated
volume by 0.067 mm³ on the two small curved tab surfaces, so the profile
uses BREP for this part. The printed mesh remains a separate STL.

[Individual estimates](interface-study/instances.csv) cover 34 of 81
instances. Four landing gear adapters use the 44.8 g figure for the 30 mm
variant in the [RJX listing](https://www.rjxhobby.com/rjx-1pcs-20mm-quick-release-tripod-aluminum-tilt-fixed-seat-landing-gear-connector-1).
Check the supplied fasteners and angle before adopting that estimate.
The [group subtotal](interface-study/budget.json) covers 43 instances and
totals 17.465 kg. The [print scenario](interface-study/printing.json)
adds 13 bodies. The resulting **18.728 kg** is incomplete. It excludes
25 CAD instances, the embedded 2311 fasteners and other unmodeled items.

The [nine mass cases](interface-study/distribution.json) vary core fill
and the assumed propeller share of each propulsion set. Inertia uses uniform
density within each represented shape, including electronic housings.
The remaining share is assigned to the motor geometry, including the set's
cable allowance. No component center has been measured. The cases combine
the checked individual tensor with placed solids using the parallel-axis
theorem. The archived table used cached solids for unchanged geometry,
the rebuilt 2341 and the new tubes. The fresh source run independently
reproduced the base mass table and tensor. These are partial estimates and
cannot determine available payload.

The [coupled plate study](interface-study/coupling.csv) represents each
plate by one horizontal displacement and its entire modeled mass. Its
stiffness is the fine-mesh force divided by the imposed displacement in
the existing isolated plate analysis. The left edges are held fixed and
a unit force is applied to the upper right edge. Neighboring right edges
are joined by equal springs. A separate steady conduction calculation uses
the earlier normalized edge conductances. Each link strength is expressed
as a multiple of the smallest corresponding plate coefficient. This checks
load sharing and energy transfer in an idealized fixture. Its frequencies
do not represent the free aircraft. Real joint stiffness, bending, damping,
loads and fatigue remain unknown.

## Electronics

The [seven-component comparison](interface-study/separation.csv) evaluates
the source and the separate spacing trial. It retains the four earlier
inferred groups and adds three candidates.

- J53 uses STEP solid 393. The [four top-side headers](interface-study/origins.csv)
  share a 4.18 mm local offset between placement origin and housing center.
  Rotating the offset reproduces all four centers to within 0.000001 mm.
  See [Phoenix Contact 1814935](https://www.phoenixcontact.com/en-sk/products/pcb-header-ptsm-05-4-hh0-25-smd-wh-r32-1814935).
- F5 uses a translated copy of the ten F4 bodies with the local Y offset
  from the F5 footprint. Several current ratings share the same 0154001.DR
  CAD filename. The [Littelfuse family drawing](https://www.littelfuse.com/assetdocs/littelfuse-fuse-154-series-data-sheet?assetguid=a8a8a462-7295-481b-a91b-d770dabf005b)
  and exact ordering codes must be checked separately.
- D6 uses the [C266556 catalog entry](https://www.lcsc.com/ko/product-detail/Schottky-Barrier-Diodes-SBD_BORN-SS34_C266556.html) and its
  [EasyEDA model record](https://easyeda.com/api/products/C266556/components?version=6.4.19.5).
  The script checks the downloaded STEP hash. Its lowest point is placed
  0.085 mm above the board, an assumption based on the nearby fuse terminals.
  The supplier file is not redistributed.

No positive solid intersections were found across these seven groups in
either model. D6 to F7 changes from 0.352 to 0.790 mm. The nearest body to
F7 in the trial is now solid 371 at 0.680 mm. J53's minimum gap changes
from 1.005 to 1.641 mm. Neither result clears the source board's five
projected courtyard violations or seven library warnings. Verify actual
package revisions, tolerance, connector insertion and the LED3 trace.

The [netlist comparison](interface-study/sdo.csv) shows the same sensor
pin, nominal 100 kΩ resistor and open ground jumper on two boards. This
supports the displayed R8 value, while the 10 kΩ code and legacy field
still conflict. Obtain design approval before editing procurement data.
[All 46 interboard records](interface-study/interboard.csv) matched the
named schematic nets. Four side harness wires connect unused source pins
to the switched rail. The [HAR-0003 link cases](interface-study/links.csv)
show two independent paths only with both nominal links open. The record
describes schematics, without inferring which parts are populated.

The [ngspice study](interface-study/indicators.csv) checks 13 isolated LED
branches across three boards. Three assumed drops including a short and
two resistance limits give 78 points. All agreed with the independent
branch calculation. The largest calculated resistor dissipation was
33.33 mW. The fixture uses nominal supply labels and fixed drops. No
semiconductor, high-current, transient or whole-board thermal behavior is
qualified by these results.

## Firmware and release

Two [desktop simulator runs](interface-study/sitl.json) used clean temporary
storage, the same pinned source and the generic quad model. Each reached
standby while disarmed. The harness read 35 fields via loopback MAVLink,
first at simulator defaults and then with selected archive defaults.
All 35 trial values read back within floating-point tolerance. This tests
storage and startup only. The remaining four questions are still open.

- The two voltage fields exceed their metadata ranges. The [source](https://github.com/ArduPilot/ardupilot/blob/20622a390035d439268cb40583b8fb62c033ed50/libraries/AP_Motors/AP_Motors_Thrust_Linearization.cpp#L159-L174)
  includes further conditional logic.
- The PWM value has no matching enum entry. The [switch](https://github.com/ArduPilot/ardupilot/blob/20622a390035d439268cb40583b8fb62c033ed50/libraries/AP_Motors/AP_Motors_Class.cpp#L129-L191)
  contains a default branch. Successful readback does not establish intended behavior.
- The avoidance bit also appears in the [source default](https://github.com/ArduPilot/ardupilot/blob/20622a390035d439268cb40583b8fb62c033ed50/libraries/AC_Avoidance/AP_OAPathPlanner.cpp#L32).
  Its runtime effect is unconfirmed.

Keep the reproducible build as the reference. The earlier linker trial
preserved the image but changes the ELF section organization. Adopting
it still needs target startup validation. No physical controller was used.

The [four inspection sets](interface-study/inspection.json) contain 44
Gerbers and eight drill files. The audit compares job functions and layer
counts, metric units, origins, termination and 1,716 drill or slot commands
against KiCad reports. The placement check covers 297 exported positions.
Arial and Karla substitutions persist. Source production archives are unchanged.
The [separate price sample](interface-study/alternate-prices.csv) covers
eleven main board placements using indexed US single-unit prices. Those
prices are historical comparisons only and stay outside the main subtotal.

## Repeat the digital work

Use the project environment and KiCad 9. Use fresh destinations for each
audit. The combined check returns 1 for recorded open findings and prints
a completed directory. Replace the example RUN path with that directory.
The trace command likewise returns 1 for the unresolved hardware contacts.
The network study needs ngspice. The placement check downloads the locked
diode file unless a copy is provided with `--diode`.

```sh
python -m quiver.variant editor interface-study
python -m quiver.variant build interface-study --boards --board-fit --interference --jobs 4 --joints --viewer --distribution
RUN=build/variants/interface-study/REPLACE_WITH_RUN_ID
python -m quiver.fabrication_review --output build/inspection
python -m quiver.interface_trace build/inspection/3310/placement-review.csv --output build/trace
python -m quiver.placement_study build/inspection/3310/placement-review.csv --output build/population
python -m quiver.network_review "$RUN/boards" --output build/network
python -m quiver.fixture_review --output build/fixture
python -m quiver.readiness "$RUN" build/inspection --output build/review-only.zip
```

The package combines a matching run, checksum-verified inspection files,
the recorded independent studies, a status summary and a quotation worksheet.
The checks reject changed sketches, incompatible input revisions, missing
contacts and modified derived files. Independent study records are archived
snapshots. Compare reruns with those records before replacing them. Successful
packaging never grants approval. The repository retains the other reports
linked from the backlog.

To repeat the desktop test, verify or populate the source checkout as in
the firmware build instructions. Use the same Python environment for Waf
and the MAVLink generator. The command builds an isolated copy and sends only
parameter read requests to the local emulator. The fixed simulator instances
121 and 122 must be available. The runtime folders are separate and do not
reuse settings from earlier runs.

```sh
python -m quiver.firmware_source
python -m venv build/sitl-env
build/sitl-env/bin/python -m pip install -r verification/firmware-build/requirements.txt
python -m quiver.sitl_review --python build/sitl-env/bin/python --output build/sitl-review
```
