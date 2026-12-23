# PT3 battery connector board trial

23 December 2026 · **HOLD for manufacture and operation**

The [battery bay](BATTERY_BAY.md) trial cleared both printed parts.
This separate 3320 candidate clears the two remaining **substrate**
intersections with battery 3410. Both guide bodies and all twelve connector
columns still overlap the modeled pack. The full assembly therefore still
has one conflicting pair. The source board, vendor geometry, procurement
list and firmware are unchanged.

## Board outline and copper

The [KiCad generator](../src/quiver/battery_edge.py) shortens the front and
two side lines and adds two locked straight edges. It regenerates the zone
fills without rewriting unrelated features. The two cuts each span 4.26 mm
in X and 4.03 mm in Y. Five of the ten [tested outlines](battery-edge/checks.csv)
passed KiCad 9.0.9 DRC with schematic parity. The others violated the
existing copper-to-edge rule. No limits or exclusions were changed.

I selected this trial to retain more space around the right via than the
two larger passing cuts. Compared with 4.28 × 4.05 mm, it gives up 0.0069 mm
of nominal pack clearance and gains 0.0145 mm of copper margin. This is a
design tradeoff with no approved tolerance budget.

| Measured quantity | Left at J9 | Right at J10 |
| --- | ---: | ---: |
| Cut face to pack solid 18 | 0.1601 mm | 0.0803 mm |
| Nearest routed track or via to cut | 0.6589 mm | 0.5186 mm |
| Margin above 0.495 mm rule | 0.1639 mm | 0.0236 mm |
| Projected area below guide before | 89.13 mm² | 70.01 mm² |
| Projected area below guide after | 80.55 mm² | 61.43 mm² |
| Reduction | 9.63% | 12.26% |

The [sweep](battery-edge/sweep.csv) measures each finite cut face against
the pack connector model and each edge against nearby routed segments
and vias. Plot X and downward Y use the KiCad auxiliary origin. Pads and
copper pours are included in KiCad's rule check. The closest routed
feature on the right is a PS1 remote-control via. The [closest point
pair](battery-edge/gap.json) was checked against the complete revised
substrate. A displacement of 0.1 mm along that line would consume the
nominal clearance. The [guide comparison](battery-edge/guides.csv) projects
each broad underside 0.09 mm onto the board top. Projected area cannot
establish contact force, strength, or retention.

The [check record](battery-edge/board.json) includes the schematic digest
for 55 nets and 268 pins, all 78 exported placements compared with the
source, and the unchanged drill command digests for 632 plated and six
unplated hits. This includes all 120 connector drill locations. Nine
footprints are excluded from the placement export by the source layout.
[ERC](battery-edge/erc.json) and [DRC](battery-edge/drc.json) report zero
errors or warnings. KiCad substituted fonts for Arial and Karla here.
Review text rendering before using any drawings. The 1.51 mm board-only
STEP is the modeled substrate. The project also declares 1.6 mm overall
thickness. Verify the finished stack, copper, solder and mating datums.

## Mechanical and numerical evidence

An [independent shape check](battery-edge/substrate.json) removed two
triangular prisms from the original KiCad export. The result matched the
new STEP in both directions, including 161 openings. The cuts remove
25.9234 mm³ in total. The assembly generator replaced only substrate solid
82 in the filtered 173-solid board. It reused the editable 2312 and 2313
bay bodies. A second generation reproduced the same layout and populated
binary BREP byte for byte.

In the review ZIP, use the populated BREP in aircraft coordinates for
geometry comparison. All 173 solids were valid after reimport. The largest
absolute change in individual volume was below 1e-9 mm³. The populated
STEP is a visualization copy. Reimport preserved 173 valid solids but a
small component near (35.7, −103.9, −9.53) mm changed from 5.55209 to
5.55361 mm³ (0.0273%). Only the BREP was used in the assembly scan.

The [standard scan](battery-edge/summary.json) completed all 3,240 pairs of
81 instances. The [17 remaining regions](battery-edge/regions.csv) match
the earlier connector and guide regions. Two substrate regions totaling
8.3832 mm³ disappeared. The raw overlap sum fell from 1,050.8952 to
1,042.5120 mm³. That calculation still misses J9 P2.

The [mesh comparison](battery-edge/mesh.csv) found **18 regions** at all
four mesh settings. This includes the six connector columns on each side,
two guide intersections with the case and four with the plug. The finest
mesh estimated 1,120.63 mm³ in total, including 77.8201 mm³ at J9 P2. The
J9 P2 values varied by less than 0.002 mm³ between settings. Mesh stability
cannot establish physical accuracy or resolve simplified vendor geometry.
Keep the two methods separate. Their totals cover the same interface.

The [mesh tool](../src/quiver/battery_mesh.py) uses the same CAD inputs
and a different intersection engine. During development some remote faces
of the full case could not be triangulated. The local comparison uses a
[bounded case section](battery-edge/mesh.json), the full plug solid and
five board solids. It rejects missing face meshes, invalid manifolds and
input volumes differing by more than 0.3%. This is a numerical consistency
check. It covers the known interface and does not replace the assembly scan.

The next decision requires dimensioned pack and connector drawings,
including the guide revision and seated position. The [connector review](CLEARANCE.md#battery-and-pcb)
documents the outstanding variant, finish and termination questions.
The case may omit internal mating cavities. No pin, guide or battery
material was deleted to clear those contacts.

## Reproduction

Use the project CAD environment and a fresh output directory for each
command. The first command builds a standalone comparison from the recorded
measurements. It includes a displacement sensitivity control and individual
column results. The browser does not run KiCad or the CAD kernel.

```sh
python -m quiver.edge_review --output build/3320-review.html
```

For the board generator use matching KiCad 9 CLI and pcbnew bindings.
Set KICAD_PYTHON to the command providing those bindings and the project
package. KICAD_CLI identifies the matching executable. The default cut can
be overridden with `--cut WIDTH DEPTH` in mm. Inspect any failed DRC in the
output directory. Only the default candidate has a recorded assembly scan.

```sh
"$KICAD_PYTHON" -m quiver.battery_edge --cli "$KICAD_CLI" --screen --output build/3320-screen
"$KICAD_PYTHON" -m quiver.battery_edge --cli "$KICAD_CLI" --output build/3320-board
```

Use the clearance-study reference folder from the engineering desk package
as RUN. The assembly command returns 1 for the recorded conflict. Check the
summary for incomplete comparisons. The margin study expects the default
cut. The separate mesh engine is optional and available with the mesh extra.

```sh
python -m quiver.battery_edge_fit "$RUN" build/3320-board --jobs 8 --output build/3320-assembly
python -m quiver.edge_margins "$RUN" build/3320-board build/3320-assembly --output build/3320-margins
python -m pip install -e './src[mesh]' -c src/constraints.txt
python -m quiver.battery_mesh "$RUN" build/3320-assembly --output build/3320-mesh
python -m pytest -q src/tests/test_battery_edge.py
```
