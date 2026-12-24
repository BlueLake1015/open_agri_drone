# PT3 design trials and engineering handover

**HOLD for manufacture and operation.** Open **Design trials** in the engineering desk. The new tab combines study selection, exportable inputs and searchable records. The 3D viewer still shows the reference assembly. P11 stays excluded.

The files here are separate experiments. No production drawing, purchasing record, flight parameter, PCB archive or hardware configuration has been changed. The assembly checks cover the mount and GNSS variants separately. Neither includes installed agricultural equipment.

## Which battery mount to study next

Keep **candidate 7** and the previous rib as comparators. The [13-design sweep](digital/ribs.csv) varied the back edge and the center and outer heights. The comparison used an exploratory limit of 0.05 g above the previous rib and retained at least its nominal rib-to-board clearance. These choices constrain this comparison only. Candidate 7 minimized both responses for rim and wall loading within that subset on the coarse mesh.

| Fine quadratic model | Added solid mass | Local PCB gap | Floor mm/N | Tab mm/N |
|---|---:|---:|---:|---:|
| Previous rib, 0 | 2.148 g | 0.665 mm | 0.6819 | 5.3429 |
| 7 | 2.167 g | 1.065 mm | 0.6330 | 4.8555 |
| 12 | 3.131 g | 0.075 mm | 0.5930 | 4.4331 |

Mass uses a solid density of 1,250 kg/m³ and the thicker, unribbed mount as zero. The [previous study](QUADRATIC.md) defines the flexible frame, 1,000 N/mm vertical springs and pressure patches. In that fixture the fine-mesh rim results for 7 improved 7.2% and 9.1% over 0. The table gives small-displacement slopes. Neither the absolute displacement under a service load nor a strength margin follows from these numbers.

The sweep fuses the rib onto a previously exported thicker mount. The assembly fuses the rib before export. A direct Boolean subtraction of these coincident models returned invalid volume differences. An independent [mesh comparison](digital/mesh.csv) at 3, 2 and 1.4 mm found identical tetrahedral connectivity after nearest-node matching, with maximum coordinate distance below 8 × 10⁻¹⁴ mm. This establishes equivalence for the sampled meshes.

The [assembly scan](digital/seven-summary.json) checked all 3,240 pairs with zero incomplete checks. It cleared both printed-part overlaps and left [one board-to-pack pair](digital/seven-comparison.json). Two guides and twelve connector columns still need mating evidence. Keep the independent [mesh check](BATTERY_EDGE.md) because the standard scan misses one contact. The PCB gap above is for the added rib only.

## Contact, vibration and cyclic loading

The [nonlinear solver](../src/quiver/bay_nonlinear.py) uses a total Lagrangian formulation with linear tetrahedra, Green strain and a Saint Venant–Kirchhoff material. It solves the full Newton tangent at each load step. The three base rim means have springs in all three axes to a fixed support. Each cover joint has two shear springs, a tension-only screw spring and four compression-only seat springs. The seat points sit 2.6 mm from the axis on the two meshed faces. Initial tension and compression balance per joint before local relaxation. These are imposed spring offsets. The actual relaxed tension can differ.

* Base and shear stiffness are 1,000 N/mm per direction. The screw uses 400 N/mm and each seat uses 150 N/mm. The three assumed preloads are sensitivity inputs. Friction, slip, fastener geometry, broad surface contact, anisotropy, material failure and the installed battery are absent.
* The [64 equilibria](digital/joints.csv) use two meshes and two upward load locations, each with a separate ramp from the preloaded equilibrium. Candidate 0 uses all three preloads. Candidate 7 uses 1 N. Each result must have a positive deformation determinant, peak residual below 2 × 10⁻⁸ N and cover force balance within 10⁻⁶ N.
* Under the 1 N tab test at medium resolution, candidate 0 opened 12, 2 and 0 of 16 points at assumed preloads of 0.1, 1 and 5 N. The lowest preload gave 9.45% more motion than the initial tangent predicted. At 1 N preload candidate 7 also opened two points. Its 0.02620 mm tab motion was almost identical to 0's 0.02619 mm. The quadratic advantage did **not** carry over to tab motion under this restraint. The two fixtures differ in support, element order and permitted motion. Mesh changes also affect contact state. Do not select dimensions from one model alone.
* Five local vibration modes use lumped print mass and the tangent at preload and at each full load. Candidate 7's first mode changed from 125.51 to 122.24 Hz under tab load on the medium mesh. These modes omit the aircraft, payload and damping.
* The [cycle screen](digital/cycles.csv) uses the volume power mean of equivalent second Piola stress change from preload. The artificial block has 1,000, 100, 10 and 1 cycles at 0.05, 0.25, 0.5 and 1 N. For exponents 3 and 5 it reports the constant range with the same power sum. It provides no fatigue life. Use a matched material curve and measured stress history for any damage estimate.

## Printed parts, tolerances and mass

The [F9P bridge](../profiles/gnss-bridge.json) builds a deck, four folded legs, feet, reliefs and nine mounting holes from dimensions alone. It replaces the shape of 2331 only in a separate trial. The first 10 mm legs overlapped four PCB bodies in [eight regions](digital/rejected-regions.csv) totaling 13.1592 mm³. Narrowing the legs to 9 mm preserves the hole axes. The revision eliminated those eight overlaps and introduced no new colliding pair. See the [second scan](digital/bridge-summary.json) and [pair changes](digital/bridge-comparison.json). The original three battery conflicts belong to the unchanged reference bay. Validate screw access, printed strength, tolerances and cable fit separately. Curved surfaces on the remaining molded stock still depend on imported blanks.

[Mass intervals](digital/mass.json) evaluate 108 reference configurations and independent lower and upper masses for each of the 16 missing CAD instances. The [editable inputs](../profiles/mass-intervals.json) use hypothetical effective densities of 1 and 2.7 g/cm³. These are deliberately illustrative. For each axis a centroid extremum occurs when every point beyond a threshold takes its high mass and every other point takes its low mass. The solver sorts points and tries all thresholds. Principal moments increase monotonically as mass is added because each central and parallel-axis contribution is positive semidefinite.

The resulting 19.41–21.41 kg range covers assigned reference geometry only. It excludes unmodeled items, separate wiring unless supplied, and 33 nested solids in 2311. It does not bound actual vehicle mass. Replace the assumed intervals before making any load decision. Add only wire segments excluded from all supplied masses. Separate trials do not alter this inventory.

## Electronics and harnesses

[Route extraction](digital/routes.csv) follows front copper from converter pin 6 to a track endpoint inside the corresponding fuse pad. It includes arcs. The sheet-resistance approximation uses length divided by width, resistivity 0.01724 Ω mm²/m and relative change 0.00393/K. It omits back-side branches, pad spreading, contact resistance, returns and parallel paths. The 10 mΩ series term is a fixture assumption.

[Heat balance](digital/heat.csv) evaluates 27 combinations of load fraction, copper thickness and enclosure heat rejection. Three converter cases share a PCB and enclosure. The assumed thermal resistances and capacities are in [rail_transient.py](../src/quiver/rail_transient.py). A matrix exponential gives the 600 s step response. The steady solution includes copper feedback and must balance heat rejected to ambient. PS1 and PS2 use the previous regulation study's efficiency assumptions. U4 uses a hypothetical 5 V, 1 A scale and 85% efficiency. None of these results establishes an operating limit.

[Pulse tests](digital/pulse.csv) compare independent numerical integration with [ngspice](digital/outputs.cir) for 24 current-limited sources and nominal 470 µF branches at half or full capacitance. A resistive load step lasts from 100 to 600 µs. Half the cases force an open at 300 µs. Current squared is integrated from 100 µs through 1 ms. The two solvers agree within 24 µV at the sampled interior times. These tests omit actual fuse clearing, converter control dynamics, inrush and wiring parasitics.

[The seven placement trials](digital/layout.csv) move one footprint at a time by ±0.1 mm on each axis with fixed copper and pours. They test artwork edits. They do not simulate component placement tolerances on unchanged pads. All 28 changes trigger clearance findings. J53 at +0.1/−0.1 mm also produces three unconnected items and four dangling tracks. The [revised route](digital/landing.json) extends three traces and shortens the fourth to reach the new centers. It refills zones for the nominal board. Nominal DRC and schematic parity are clean and drill commands match. All four fixed-pour perturbations retain connectivity but have other violations. Confirm library geometry, differential impedance, connector fit and the seven moves. R8 remains the 100 kΩ trial with JP5 normally open. The 10 kΩ ordering conflict requires a design decision.

[Harness fault enumeration](digital/wiring.csv) simulates 143 opens and 394 swaps across the 28 IDs, including four R2/R33 population states on HAR-0003. Fourteen opens and 18 swaps preserve the modeled net partition. A shared net can mask a missing conductor. Inspect individual contacts before relying on continuity across assembled boards. HAR-0018, 0027 and 0028 lack sufficient contact identity. HAR-0008 through 0011 still combine a signal with ground at the same labeled contact. HAR-0012 and 0013 retain the gauge discrepancy and unused-pin issue. Do not infer corrected pinouts.

## Supplier evidence and release decisions

The [Molex drawing for 46437-9206](https://www.molex.com/content/dam/molex/molex-dot-com/products/automated/en-us/salesdrawingpdf/464/46437/464379201_sd.pdf) lists 46436-9206 and 46562-9206 receptacles. The [series table](https://www.molex.com/en-us/products/series-chart/46437) identifies the six-circuit plug without guides. The [Tattu listing](https://gensace.de/products/tattu-4-0-30000mah-53-2v-35c-14s1p-lipo-battery-pack-with-molex-plug) identifies a Molex variant but does not establish that the modeled pack uses either mating assembly. Obtain the actual part numbers and seated drawing before changing contact geometry.

The board has 1.60 mm nominal stack-up including two 0.01 mm mask layers. Subtracting these leaves 1.58 mm, equal to the drawing minimum. The STEP substrate's 1.51 mm matches the internal layers without external copper or masks. It cannot establish the finished thickness. The [sensitivity table](digital/stack.csv) varies the nominal thickness and whether to count mask. Confirm the finished stack definition, tolerance, separate guides and all 120 plated holes with the supplier and fabricator.

The [MR82 supplier FAQ](https://www.nanoradar.com/Products_UAV-Radar-MR82.html) describes UART support for its open-source controller firmware. The project cable table specifies CAN. Confirm the actual firmware and peer before accepting HAR-0017. Keep the S2 and S2L references separate.

### Backup GNSS screen

[Matek marks the M9N-G4-3100 as discontinued](https://www.mateksys.com/?portfolio=m9n-g4-3100). The [Holybro DroneCAN M9N](https://docs.holybro.com/gps-and-rtk-system/m8n-m9n-m10-gps/dronecan-m9n-m8n/overview) is a candidate for a separate mounting and electrical study. Its listed 54 mm diameter by 14.5 mm package extends 7 mm beyond each side of the J11 footprint’s 40 mm square marking. It has a different compass and requires a separate cable, mounting, power and firmware review. The [standard M10 secondary variant](https://holybro.com/products/m10-gps) uses a serial and I²C interface. Keep it out of the existing CAN cable comparison.

The [16 envelope checks](digital/backup.csv) center the two packages at J11, aircraft X 0 and Y 85.5 mm. The comparison removes solids 195–205, assumed to be the original receiver and its local hardware. It retains the four standoffs, the remaining 195 filtered 3310 solids and the trial cap. At Z 36.195 mm neither proxy gave positive overlap. Lowering the cylindrical envelope 1 mm intersected five bodies. This screen omits small parts, other assemblies, cable sweep and the proposed adapter. J11’s two Ø3.2 holes and the existing supports do not establish attachment compatibility. No BOM substitution is approved.

## Firmware and release checks

The [read-only rebuild](digital/startup.json) matched the archived binary, ABIN and APJ after normalizing the final newline. The new ELF check matched the two linker symbols and all 40 Thumb function pointers with the archived image. The [disarmed startup regression](digital/order.json) reversed all default entries across eight archive combinations, once with normal visibility and once with groups unhidden. All 4,256 requested values matched. No network except loopback was available. No writes or arming commands were issued.

The two voltage ranges, PWM enum and avoidance option still need [maintainer review](DETAIL_REVIEW.md). The simulator establishes storage and visibility only. Startup on the embedded CPU and use of the read-only linker change remain unverified.

Use the desk's 22 assembly inspection rows, quote and alternate-part forms and [open items](OPEN_ITEMS.md) with the actual configuration. The 91 unpriced order lines, 89 PCB alternatives, fastener and assembly questions, licensing review, field requirements, approvals and physical evidence remain open. No supplier requests were sent and no pricing or sign-offs were invented.

## Reproduction

Run from the repository root in the project environment. The quick checks recompute mass intervals, circuit predictions, wire partitions and derived tables. They verify stored CAD, nonlinear, simulator and KiCad results for consistency. They do not execute external solvers. The full builds below need the optional tools. Use fresh output paths. The original profiles remain active.

```sh
python -m quiver.digital_review
python -m pytest -q src/tests/test_digital_review.py
python -m quiver.mass_box build/intervals.json --profile profiles/mass-intervals.json
python -m quiver.gnss_bridge build/bridge
python -m quiver.battery_bay --parts-only --recipe profiles/battery-stiffness.json --rib profiles/battery-rib-7.json --output build/rib-seven
python -m quiver.digital_sheets build/bridge build/rib-seven build/review-sheets
```

Each drawing uses a binary STL checked for closed edges, orientation and volume. The exporter removes triangles that rounded to repeated vertices before testing the result. Inspect the BREP and STEP files independently. Drawing dimensions are nominal and these meshes are for review only.

Use the same reference directories as [the quadratic study](QUADRATIC.md#reproduce-the-comparison). Set RUN to the clearance-study mechanical report, THICK to the thicker assembly, RIB to the previous ribbed assembly and BOARD to the 3320 trial. The scan commands return 1 for the recorded overlaps. Check summary, comparison and individual regions before proceeding.

```sh
python -m pip install -e './src[quadratic]' -c src/constraints.txt
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m quiver.gnss_bridge build/bridge-assembly --assembly "$RUN" --jobs 4
python -m quiver.battery_edge_fit "$RUN" "$BOARD" --recipe profiles/battery-stiffness.json --rib profiles/battery-rib-7.json --output build/seven --jobs 4
```

Rebuild the mesh and load studies sequentially on machines with limited memory. The sweep expects the recorded thicker mount and cover. Selector 0 reproduces the previous rib.

```sh
for i in $(seq 0 12); do
  python -m quiver.rib_sweep "$THICK" "$RUN/models/3410_battery.binbrep" "$i" coarse "build/sweep/coarse/$i" || exit 1
done
for level in medium fine; do
  for i in 7 12; do
    python -m quiver.rib_sweep "$THICK" "$RUN/models/3410_battery.binbrep" "$i" "$level" "build/sweep/$level/$i" || exit 1
  done
done
python -m quiver.rib_equivalence build/sweep build/seven build/mesh.csv
for level in coarse medium; do
  for p in 0.1 1 5; do
    python -m quiver.bay_nonlinear "$RIB" "$level" "$p" "build/n-$level-$p.json" || exit 1
  done
  python -m quiver.bay_nonlinear build/seven "$level" 1 "build/seven-$level.json" || exit 1
done
```

Compare outputs to the [digital records](digital/). Use `python -m quiver.digital_review --collect build/sweep` only when intentionally refreshing the repository's rib and derived CSVs. That command reads the nonlinear JSONs already in the repository. Review and update source records separately.

For the board trials use the KiCad 9.0.9 Python bindings and CLI in the existing [board workflow](CLEARANCE.md). The reference includes the recorded pours. For the transient run use ngspice 42. The thermal and pulse cases use the checked-in route table. Compare the newly extracted routes before using them.

```sh
python -m quiver.native_trial --cli "$KICAD" --recorded-fills --output build/main-review
python -m quiver.layout_trials build/main-review/main_pcb "$KICAD" build/layout-trials
python -m quiver.j53_trial build/main-review/main_pcb "$KICAD" build/landing
python -m quiver.rail_transient build/output-pulse --ngspice "$NGSPICE"
python -m quiver.backup_fit build/main-review/candidate/placement-review.csv "$RUN/models/2412_review_candidate.step" build/backup.csv
```

For the separate [firmware build](firmware-build/README.md) use the pinned toolchains and a clean source checkout. The order comparison requires the matching host binary and locally generated dialect from [archive-sim.sh](archive-sim.sh). Its namespace must expose loopback only.

```sh
bash verification/firmware-build/check-startup.sh build/startup.json
bash verification/order-sim.sh "$SITL_BUILD" build/order.json
```

Regenerate the [desktop](OFFLINE.md#automated-desktop-regression) with the reference drawings and stock package. Exercise all 13 ribs and 27 thermal selections with the browser check. Download the settings and replay them from the repository. Only the recorded combinations are available.

```sh
python -m quiver.desk "$RUN" "$DRAWINGS" --stock "$STOCK" --output build/desk-trials --zip build/desk-trials.zip
node verification/desk-check.mjs build/desk-trials build/ui-check "$BROWSER_PACKAGES"
python -m quiver.trial_profile build/ui-check/trial.json build/my-comparison
```

To bundle the three printed parts, separate 3310 artwork and review sheets locally, run the following command using the recorded builds. The packer checks geometry and artwork hashes and verifies the ZIP. Keep the 3320 board trial from the earlier study separate.

```sh
python -m quiver.trial_package build/bridge-assembly build/seven build/landing/main_pcb build/trial-package build/trial-package.zip
```
