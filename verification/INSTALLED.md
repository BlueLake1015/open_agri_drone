# Quiver PT3 installed component review

**Manufacture and operation remain on hold.** The current F9P trial has one interfering pair. The two collision methods disagree on one connector region. The four vertical holes in the cap coincide with the LiDAR. The insert instruction conflicts with that stack. No agricultural equipment has been selected, installed or qualified. P11 remains excluded.

In the extracted engineering kit, open `index.html`, choose **Curved wire trials** and press **Show all curves in 3D**. Change the insertion depth and selected wire. The overlay highlights the selected span in amber and draws assumed plugs as transparent boxes. Rotate the model to inspect the two board levels. The separate `installed/depth-*/exits.step` files each contain four boxes and ten swept wires in aircraft coordinates. Load one at a time with the [combined trial](COMBINED.md). The overlay does not hide curves behind solids.

## Battery

The [reconciliation](installed/battery.csv) matches each connector column to its plotted X position and orders the two pieces on each guide against pack solid 18 by X. The standard CAD scan reports 17 regions totaling 1,042.512 mm³. All four [mesh resolutions](battery-edge/mesh.csv) identify 18 regions. The finest gives 1,120.627 mm³, including 77.820 mm³ at J9 P2. The total difference also includes small differences in the other regions. Never add the mesh and standard totals together. The independent mesh rerun with the combined substrate reproduced the earlier measurements.

Both guides and all twelve connector columns remain on hold. Resolve the physical pack SKU, case and mating revisions, press-fit or solder requirements, finished drill sizes and tolerances before another geometry change. Removing a contact from the model would conceal the issue.

## Cap and LiDAR

The archived Step 20 figure marks eight side locations and four vertical positions. The four vertical axes match the 3210 LiDAR model within the precision of the [recorded measurements](installed/cap.csv). Each 3.3 mm through hole spans 4.65 mm. The listed 5.7 mm insert exceeds this span by 1.05 mm. The side locations are distinct 4 mm bores with 6.2 mm straight lengths.

Step 21 lists M3×8 screws with washers. An ideal 3 mm shaft and 6 mm OD washer with an assumed thickness of 0.4–0.6 mm leave 2.75–2.95 mm of shaft inside the modeled 4.8 mm sensor cylinder. The proxies have zero measured volume overlap at all twelve placements. The sensor cylinder has zero nominal radial clearance to the shaft. Thread type, thread depth, head clearance, washer thickness, tolerances and retention remain unknown. The archived total of 50 FAST-021 entries includes four at issue. Obtain a reviewed drawing before changing the count.

## Cable space

The [plug study](installed/plugs.csv) uses Phoenix Contact's published bounding dimensions for [1704857](https://www.phoenixcontact.com/en-mx/products/pcb-connector-ptsm-05-4-p-25-wh-1704857), [1704858](https://www.phoenixcontact.com/en-pc/products/printed-circuit-board-connector-ptsm-05-5-p-25-wh-1704858) and [1704859](https://www.phoenixcontact.com/en-mx/products/pcb-connector-ptsm-05-6-p-25-wh-1704859). The widths are 11.1, 13.6 and 16.1 mm. All three are 5 mm high and 15 mm long. The study centers the boxes on the projected header bounds and varies insertion relative to the most outward projected header vertex. It excludes each plug's own header from the box collision check. The fifth position on J43 has no conductor in this four-wire trial.

| Assumed insertion | Free span range | Smallest sampled bend radius | Smallest wire gap |
|---|---|---|---|
| [3 mm](installed/depth-3/paths.csv) | 26.43–31.91 mm | 5.25 mm | 0.78 mm |
| [5 mm](installed/depth-5/paths.csv) | 28.82–34.43 mm | 6.95 mm | 0.80 mm |
| [7 mm](installed/depth-7/paths.csv) | 31.28–37.00 mm | 8.19 mm | 0.81 mm |

The earlier straight probes used pad positions below both boards. These cubic Bézier curves start and end at assumed free plug faces. Each curve has a vertical tangent at the battery board and a horizontal tangent at the main board. The nominal wire radius is 0.75 mm. The screen rejected distant solids using 16 subdivided control hulls per curve with a 3 mm allowance. It measured centerline distance to the remaining candidates in the 938-solid assembly. The reported lower bound on gap to the installed solids is capped at 2.25 mm. All 135 wire pair checks had positive margins. None of the 120 wire and box checks showed volume interference.

The 56 mm archived cuts cannot be validated from free length alone. Confirm connector seating, actual wire exits, insulation, bend allowances, slack, retention and terminations. The electrical ambiguities and HAR-0003 stock shortage remain open.

## Deeper pockets and mass

The [72 additional joint cases](installed/pockets.csv) compare the separate 6 mm board insert trial with the 5 mm rib 7 mount on three quadratic meshes. The support selector excludes only the three known board pockets at their top face. The largest absolute change in predicted travel is below 0.000001 mm and no seat count changes. This difference is smaller than the variation between meshes. These loads act on the floor and cover tab. They do not test local insertion, pullout or the remaining 1.203 mm floor.

The [mass study](installed/distribution.json) updates five polymer bodies and retains the other assumptions from the clearance study. A 0.4 mm sampling grid missed the adapter volume by 6.91%, so the revised study uses 0.2 and 0.1 mm grids with CAD volumes. The shell model assumes 2.4 mm walls, 0.8 mm skins and 1.25 g/cm³ material. At 20% core fill, the 65-instance partial estimate is 18.912 kg, down 0.77 g from the earlier estimate. The 16 missing instances include both populated boards. Extra hardware in 2311, loose wiring and equipment outside the model remain excluded. The viewer's 43-instance subtotal has a narrower scope. Neither is gross mass.

## Ground copper and startup

The [ground report](installed/returns.csv) covers 32 nets on the two trial layouts. It uses [samples](installed/ground.csv) along straight tracks and signed arcs at up to 0.2 and 0.05 mm spacing. At the finer setting, 140,608 samples test whether a filled GND zone exists on either immediately adjacent copper layer. On 3320 the lengths without such a fill are 24.31% of CAN H and 21.51% of CAN L. The [101 signal vias](installed/transitions.csv) have nearest through GND via distances up to 35.60 mm. This excludes ground pads, traces, other reference nets, local impedance, continuity, coupling and actual return current. Review the battery CAN pair first.

The [restart test](installed/restart.json) runs eight combinations on isolated disarmed SITL. For each combination, two independent starts reuse copies of the fresh 16 KiB simulator storage image. The first repeats the same defaults and matches all 2,128 selected values across the eight cases with unchanged reported types. The second loads only the base file and matches all 2,016 base requests. For the 112 removed overlay entries, 40 still match, 56 differ and 16 are unanswered. Four OA_BR names account for the missing replies in each of four cases. Matching a default alone cannot establish that it persisted. The test only sends parameter read requests. No target startup, navigation or fault response was exercised.

## Reproduction

Use the repository environments and reference run described in [the combined study](COMBINED.md). Set D to the directory containing cad, boards and sheets. Use a fresh directory for each run. The review commands return success when recorded checks reproduce. HOLD remains in force.

```sh
python -m quiver.installed_checks
python -m pytest -q src/tests/test_installed.py
mkdir build/installed
python -m quiver.installed_review "$RUN" "$D/cad" "$D/sheets" build/installed/models
"$PCB_PYTHON" -m quiver.ground_review "$D/boards" build/installed/artwork
bash verification/restart-sim.sh "$SITL_BUILD" build/installed/restart.json
python -m quiver.battery_mesh "$RUN" "$D/cad" --output build/installed/mesh
mkdir -p build/installed/pocket/models
cp "$D/sheets/2312-pocket-only.brep" build/installed/pocket/models/2312-trial.brep
cp "$D/cad/models/2313-trial.brep" build/installed/pocket/models/
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
for level in coarse medium fine; do
    python -m quiver.seat_contact build/installed/pocket "$level" 2 "build/installed/p-$level.json" || exit 1
done
```

For a free wire experiment copy `profiles/connector-exits.json` and pass the edited file with `python -m quiver.exit_paths "$RUN" "$D/cad" build/installed/custom --recipe my-exits.json`. This checks wires against the assembly and each other. The full plug study uses the reference recipe and also checks the ends against the box faces. The recorded results came from individual runs, with the three insertion settings screened separately on the same serialized parts. Review generated evidence before updating stored results. The `--collect` switch on `installed_checks` only regenerates derived CSVs.

## Release dependencies

| Area | Evidence still needed |
|---|---|
| Fabrication | Approved pack and mating stack, PCB limits, harness pin views, sensor hardware, fastener details and measured build tolerances |
| Electronics and firmware | R8 and jumper decision, verified components, converter and signal measurements, maintainer decisions, target startup and radio tests |
| Mechanics | Material and joint measurements, verified masses, complete service loads, strength, fatigue, environmental and field validation |
| Procurement | Supplier responses for 93 unpriced lines, review of 90 component sites and asset permissions |
| Application | Equipment and product selection, site and operator details, compatibility, containment, maintenance, independent hazard assessment and applicable authorizations |
