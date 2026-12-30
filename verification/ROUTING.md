# Quiver PT3 battery board routing study

**HOLD for fabrication and operation.** Both 3320 projects are separate trials. The unchanged mating geometry still has the conflict between both guides, twelve connector columns and the pack. The independent mesh identified 18 regions. The work here changes the substrate perimeter and board routing only. The original BOM, board, flight parameters and firmware are unchanged. P11 remains excluded.

## Which design to review

Start with **Inset** for the mechanical and power review. It increases clearance at both corners while preserving the previous J8 zone area. Use **Linked** to investigate CAN return paths. Its extra ground trace improves sampled coverage under CAN H, changes the J8 power zone and leaves substantial gaps under CAN L. Neither version has an approved connector, stack or current rating.

In the extracted engineering kit, open `index.html`. Use the Inset and Linked buttons to compare the same view. The J9 view labels P1 through P6. Ground link focuses on the inside curve near the front left corner. CAN vias shows the three transitions and two new ground vias. Right corner shows the revised PS1 control route. The drawing superimposes selected layers for comparison. Open the KiCad projects to inspect individual layers.

| File in kit | Purpose |
|---|---|
| `inset/battery_pcb/Front_PCB.kicad_pro` | Editable first candidate |
| `linked/battery_pcb/Front_PCB.kicad_pro` | Editable ground link candidate |
| `fit/3320-placed.step` | 173 solids in aircraft coordinates, including the drilled substrate |
| `inset/drilled.step` and `linked/drilled.step` | Board-only exports with vias in KiCad coordinates |
| `battery-routing.json` | Editable cut, control route and ground via settings |
| `routing/` | Recorded comparisons, power model inputs, checks and saved zone fills |
| `SHA256SUMS` | File integrity manifest |

The installed STEP replaces the old board at its existing pose for review. Hide the old 3320 instance when comparing. The plotted copper, solder and connector deformation are outside this model.

## Mechanical results

The previous symmetric 4.26 × 4.03 mm trial had 0.1601 and 0.0803 mm of substrate clearance and 0.1639 and 0.0236 mm of routed copper margin at the left and right cuts. The [new measurements](routing/corners.csv) use the same fixed pack and CAD datums.

| Quantity | J9 left | J10 right |
|---|---:|---:|
| Cut width × depth, mm | 4.42 × 4.30 | 4.80 × 4.30 |
| Gap to pack solid 18 at 1.51 mm substrate | 0.2236 mm | 0.2259 mm |
| Gap at 1.60 mm centered envelope | 0.1836 mm | 0.1841 mm |
| Track or via margin above 0.495 mm rule at cut | 0.1227 mm | 0.1844 mm |
| Projected area underneath guide | 79.63 mm² | 59.69 mm² |
| Previous projected area | 80.55 mm² | 61.43 mm² |

The area reduction is a tradeoff requiring a retention review. The 1.60 mm model extends the substrate 0.045 mm on each face to bracket the nominal outer copper and mask thicknesses. It is a uniform geometric approximation. At each thickness the substrate was screened against all 80 other assembly instances. The [160 external checks](routing/external.csv) found no substrate volume overlap. These are incremental checks of the changed body. Internal board contacts and unchanged components remain outside the check.

The [216 corner cases](routing/bounds.csv) include two sides, two thicknesses and 54 combinations of translation, rotation, outline and copper registration errors. All sampled bounds on the local gap and track or via margin remain positive. The smallest pack bound is only **0.00748 mm**. The model uses the maximum chord swept around the assembly origin and assumes rigid motion. This is a sensitivity calculation without certified process limits. The routed margin excludes pads and pours. KiCad checks the complete layouts at nominal dimensions.

## Electrical checks

Both projects used KiCad 9.0.9. Two independent builds produced byte-identical layouts for each version, including filled zones. ERC, DRC, all-track checks and schematic parity returned zero findings. The source schematic, project rules, 55 nets, 268 pins, 78 exported placements and 120 connector hole positions are unchanged. Nine footprints remain excluded from placement export. The inspection drawings used font substitutions for Arial and Karla.

The PS1 control via moves from (190.95, 146.35) to (190.8, 145.75) mm. The route and left CAN H turns move inward. Two new 0.3 mm ground drills sit at (167.2, 65.2) and (171.2, 76.2) mm. KiCad reports ground fill at their centers on all four copper layers. The greatest nearest-ground-via distance at the three CAN transitions falls from 35.60 to 2.37 mm.

The [opening map](routing/openings.csv) reconciles 634 plated hits, six nonplated hits and seven circular Edge.Cuts features with 647 STEP openings. The other board-only export omits the 486 vias and has 161 openings. Each STEP circle was matched by diameter and center to a unique entry. The largest coordinate or diameter difference was 0.000498 mm after export rounding. The [geometry comparison](routing/geometry.json) also checks the cut shape and via volume. The 1.20 mm J9/J10 entries are retained pending supplier and fabricator review of the plated finish and final bore dimensions.

| Trial | CAN H without adjacent ground fill | CAN L without adjacent ground fill | In1 J8 fill |
|---|---:|---:|---:|
| Previous | 24.31% | 21.51% | 870.381 mm² |
| Inset | 24.16% | 21.51% | 870.381 mm² |
| Linked | 3.91% | 20.41% | 869.244 mm² |

[Trace measurements](routing/signals.csv) use midpoint samples up to 0.05 mm apart on branching copper. The Linked trial adds two connected 0.30 mm segments on In1 from (107.5, 137.7) through (109.05, 139.25) to (109.05, 141.5) mm. This allows additional ground fill around the inside curve. The samples do not establish impedance, current continuity or EMI performance. The power zone loses 1.137 mm². Check local current density, temperature and return behavior before considering adoption.

## J8 and J9 electrical model

The [20 direct calculations](routing/sheets.csv) use the actual zone outlines and pad geometry on four nominal 35 µm layers, square raster cells with four neighbors, and equipotential drill rims. The 56 vias, four J8 through holes and 50 J9 power holes couple the sheets through ideal barrel resistors. The assumed plating is 20 µm. Barrel conductance uses the nominal drill circumference and the distance between copper midplanes. Grid pitches range from 0.2 to 0.0625 mm.

One square denotes the resistance of a square of sheet copper. The all-layer model ties each terminal to the rims on all layers. The front model connects external terminals at the front rims only. The [six-port reductions](routing/ports.json) tie J8 to one port and the ten sites of each J9 power column to one of five ports. P6 is excluded because it carries CAN L. The zero-contact-resistance results match independent direct solves. The [200 contact cases](routing/contacts.csv) vary the series resistance per column and double one column at a time. The viewer shows the 100 finer-grid cases.

At the finest grid with ideal all-layer terminals the normalized sheet resistance is 0.094047 squares for Inset and 0.094089 for Linked. The difference is comparable to grid sensitivity. In the Inset model, P1 carries 73.31% of the normalized current with ideal contacts, 37.66% at 0.1 square per column and 20.31% at ten squares. The strong dependence on these assumed values prevents inferring real contact currents from geometry. No measured contact resistances, thermal boundary conditions, transient model or pack-side conductors were supplied.

## Reproduction

Run from the repository root with the project Python environment. The quick checks rebuild both artwork texts using the recorded fills and solve all reduced contact cases. They do not require KiCad.

```sh
python -m quiver.routing_review
python -m pytest -q src/tests/test_routing.py
```

For a new study use the clearance reference run and combined F9P CAD directory described in `verification/COMBINED.md`. The two KiCad commands use its matching KiCad 9 Python and CLI environment. The direct and reduced sheet commands need Matplotlib and the optional quadratic dependencies. Use fresh output directories. The project package command verifies the recorded study and is intentionally specific to its revision.

```sh
d=build/route-study
mkdir "$d"
"$PCB_PYTHON" -m quiver.battery_routing "$KICAD" "$d/boards"
"$PCB_PYTHON" -m quiver.routing_extract "$d/boards"
python -m quiver.routing_fit "$RUN" "$CAD" "$d/boards" "$d/fit"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
for pitch in 0.2 0.125 0.1 0.08 0.0625; do
    python -m quiver.routing_sheet "$d/boards" "$d/sheet-$pitch.csv" --pitch "$pitch" || exit 1
done
for pitch in 0.1 0.0625; do
    python -m quiver.routing_contacts "$d/boards" "$d/ports-$pitch" --pitch "$pitch" || exit 1
done
python -m quiver.routing_package "$d/boards" "$d/fit" "$d/kit"
node verification/routing-check.mjs "$d/kit/index.html" "$d/preview.png" "$BROWSER_PACKAGES"
```

The recorded fit used the serialized combined assembly and was cross-checked against the original board. For a custom variant copy `profiles/battery-routing.json`, edit the copy and pass `--profile path/to/copy.json` to `quiver.battery_routing`. Inspect the new projects and separate outputs directly. A changed project with any DRC finding stops the generator. The `--collect` switch on `quiver.routing_review` refreshes only derived tables from recorded inputs.
