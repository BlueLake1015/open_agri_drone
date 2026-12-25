# Quiver PT3 combined F9P design trial

**[Installed component review](INSTALLED.md)** · Inspect plug and wire models, the cap and LiDAR conflict, both battery scans, PCB ground coverage and restart results. Manufacture and operation remain on hold.

**HOLD for manufacture and operation.** The current assembly combines five printed parts and two PCB studies. It has no installed agricultural system. The original BOM, board layouts, parameters and firmware archive remain unchanged. P11 stays excluded.

In the extracted engineering kit, open `index.html`. Use **Bay**, **Sensors** or **Stack** to isolate a group. Select **Cable obstructions** and **Show blocked line in 3D** to follow a pad-to-pad probe while rotating the assembly. Select the board and battery in the overlap list to inspect that pair. The mass worksheet covers only 43 of 81 placed instances. Its 14.468 kg subtotal excludes all seven changed items and cannot be used as gross mass. Downloading the base mass overrides does not export the combined recipes.

## What changed

| Part | Geometry in the assembly | Remaining decision |
|---|---|---|
| 2311 | Native adapter with 16 bores and the same 33 nested hardware bodies as the reference trial | Verify the head envelopes and converter lead clearances |
| 2312 and 2313 | Rib 7 and thicker bay centers on retained shoulders | Measure stiffness, tolerances and insert engagement |
| 2321 | New native sensor frame with 22 cylindrical mounting features and two camera pockets | Inspect cable clearance, load path, radar registration and wall thickness |
| 2331 | Native bridge with 9 mm legs for the F9P | Verify screw access, strength and cable clearance |
| 3310 | Seven placement changes on the filtered main assembly with the review lead lengths | Confirm component bodies, R8, connector engagement and current paths |
| 3320 | Populated board with both 4.26 × 4.03 mm corner changes | Obtain mating and guide dimensions and finished board tolerances |

The first sensor frame [intersected the camera](combined/rejected-regions.csv) at two points totaling 134.1575 mm³. Two 10 mm diameter, 1.6 mm deep recesses eliminated those contacts. The new frame also changes the two short rear sockets from 4.9935 to 6 mm. These nominal dimensions do not establish an insert process.

Check the [assembly summary](combined/summary.json), [comparison](combined/comparison.json), [contact regions](combined/regions.csv), [registered faces](combined/seating.csv) and [65 cylindrical features](combined/bores.csv). The standard collision calculation tests pairs of distinct BOM instances. Contacts inside a board or nested assembly are outside that calculation. The independent [battery mesh results](battery-edge/mesh.csv) identify a connector region at J9 P2 missed by the standard scan. Both guides and twelve connector columns still require supplier evidence. Do not remove contact geometry to obtain a clear scan.

The [trial pockets](combined/pockets.csv) in a **separate** 2312 model increase three depths from 5 to 6 mm. Each retains 1.203 mm to the floor. The model checks the three removed volumes and full disk of remaining material. The combined assembly and structural runs retain the original depths. Actual installation depth and bottom thickness are unresolved. Four Step 20 cap positions still lack confirmed insert assignments.

The [separate backup receiver tray](combined/tray.json) follows the four standoff axes found in the STEP model. J11 has two mounting pads in the board artwork. Reconcile this difference before selecting a receiver. The 54 × 14.5 mm cylindrical proxy sits on a 4 mm deck with a lip and cable window. The tray and proxy cleared 222 neighboring board bodies and the cap after removing the 11 archived receiver bodies. This only tests nominal envelopes. Retention, screw heads, wiring, electrical interface, firmware, interference with reception and orientation are unverified. The tray is excluded from the combined assembly.

## Battery and cable fit

The [corner budget](combined/margins.csv) compares 54 combinations per side. Rigid translation and the maximum chord swept by a substrate corner under yaw reduce the local pack gap. Outline error affects both the gap and copper clearance. Copper registration reduces the latter separately. Only **6 of 54** right-side cases keep positive lower bounds on both margins, compared with 52 on the left. The nominal right copper margin is 0.02356 mm above the project rule. These are sensitivity cases without process distributions. A negative bound means that clearance cannot be assured.

[Ten conductor spans](combined/endpoints.csv) use KiCad pad XY coordinates on the two substrate bottom planes. The [20 cylindrical probes](combined/cables.csv) use radii of 0.75 and 1.5 mm. Every direct span intersects a beam, the upper plate and both board mounts. The archived 56 mm cuts exceed these straight distances by only 2.90–8.98 mm. Connector exits, wire bends, installation slack and alternate routes are unknown. The display line is an overlay through the obstacles.

The [wiring comparison](combined/conflicts.csv) removes individual graph edges to test whether continuity resolves ambiguous documentation. On each of four ESC leads, either W4 or W5 omission removes the apparent signal-to-ground merge. Those hypotheses differ electrically. On each side harness, W7 and W8 reach switched power despite unused labels. Omitting both leaves two hidden opens and one hidden swap per side. These are diagnostic experiments only. Obtain connector end views, ratings, compatible terminations and a corrected wire schedule before assembly.

## Joint sensitivity

The [240 load cases](combined/contacts.csv) compare the earlier rib and candidate 7 under two load locations and three assumed preloads. They use 3 and 2 mm global mesh targets at first and second order, plus 1.4 mm at second order. The prints are linear elastic with small strains. Screw tension and seat compression are unilateral. The 39 influence vectors cover 37 joint directions and both pressure patches. The solver starts with all springs present, removes inactive reactions and verifies the active set, force balance and displacement residual. This isolates contact nonlinearity. The earlier finite-displacement model remains a separate comparison.

| Fine quadratic model, 1 N preload and 1 N applied | Earlier rib | Rib 7 |
|---|---:|---:|
| Floor travel, mm | 0.03925 | 0.03630 |
| Tab travel, mm | 0.03664 | 0.03668 |
| Open seats under floor load | 2 | 2 |
| Open seats under tab load | 4 | 4 |

Rib 7 reduces floor travel by 7.5% in this fixture. The 0.00004 mm difference in tab travel is smaller than the change on mesh refinement. The model omits installed pack loads, broad frictional contact, print anisotropy and failure. Point contact results remain sensitive to the mesh and restraint model.

## Electrical evidence

* The [main assembly comparison](combined/comparison.json) moves three existing large bodies and adds 27 bodies to the 206-body model. It includes all seven moved component groups. F5 uses the translated F4 package, D6 uses a pinned supplier file with assumed height and J53 uses an inferred datum. Remaining components below the display filter are absent.
* The rebuilt board projects use KiCad 9.0.9. The 3310 trial uses stored fill polygons for reproducibility. A fresh refill changed polygon coordinates. The builder checks zone definitions, complete layout hashes, ERC, DRC, schematic parity and drills. The main 100 kΩ trial and open JP5 need designer review. [Strap cases](combined/strap.csv) compare 10 kΩ and 100 kΩ for three hypothetical leakage currents. An open jumper provides no DC return through that branch. No logic threshold or sensor behavior is assumed.
* The [registration study](combined/registration.csv) shifts a rectangular 1:1 aperture relative to fixed copper, then evaluates the minimum overlap over sampled signs of translation and rotation for each component. The rotation is around its package origin. Z1 retains 76.16% in the most displaced sample. This excludes real paste apertures, terminal geometry and solder wetting. It provides no yield estimate.
* [Signal lengths](combined/signals.csv) include planar arcs and count vias separately. The [delay screen](combined/skew.csv) assumes uniform effective relative permittivity of 2.8 or 4.2. ETH1_3A has the largest sampled planar imbalance, 20.335 mm or about 139 ps at 4.2. Branched CAN totals are excluded from delay estimates. Verify return planes, coupled impedance, branches, barrels and connector models before applying timing criteria.
* The [power paths](combined/paths.csv) separate shared, fuse and capacitor branches. The 48 [charging cases](combined/charge.csv) use a no-load, current-limited source with 3% droop at the reference current. They vary copper thickness, capacitance, ESR and assumed limits. Charging reaches 95% in 0.186–2.030 ms. The piecewise solution agrees with [ngspice](combined/charge.cir) within 2 µV at sampled times. This omits input hot plug, real converter and fuse behavior, ground returns and pad spreading. U4 uses a hypothetical 1 A reference.

## Firmware and release

The [standby regression](combined/standby.json) runs all eight parameter sets on the quad and X host models. Both simulated GPS enables are zero. The reader discards the first observed value for every key and keeps checking each heartbeat for arming. All 4,288 requested readbacks matched. This tests standby and reader recovery without flight commands. It does not evaluate navigation or flight fault response.

The generated read-only linker trial reproduced the archive, including the APJ after normalizing its final newline. The [vector check](combined/vectors.json) verifies the stack, reset symbol, 183 Thumb handler entries and exact startup bytes. It also reruns the 40-constructor comparison. Board startup and adoption of the linker change remain open. The [39 source locations](combined/consumers.csv) support [four maintainer decisions](handover/firmware.csv). Both voltage values exceed metadata ranges, PWM type 10 falls through despite failing the normal predicate, and the named avoidance bit zero appeared only in its definition in the selected code. Leave archived values unchanged until reviewed.

The kit includes a 142-line review BOM. Seven changed entries need fresh review. Removing the two archived board prices increases the unpriced order count from 91 to 93. The quote form leaves vendor evidence blank. The component form covers 89 candidates and the R8 conflict. No vendor contact, order, qualification or approval is implied. Check [supplier evidence](offline/sources.csv), assembly hardware, site and operator requirements, material compatibility, ingress protection, service plans, independent hazard review, rights and field evidence before any release decision.

## Reproduction from the repository root

For the quick replay use the project environment with Python 3.12. This validates stored evidence, resolves the contact equations again and recomputes the sensitivity tables. It does not launch external simulators or CAD jobs.

```sh
python -m quiver.combined_review
python -m pytest -q src/tests/test_combined.py
```

For a new assembly, use the clearance-study run produced by `python -m quiver.variant build clearance-study --viewer --interference --jobs 6 --distribution`. That reference scan has known collisions. Supply the resulting directory as RUN. Use the KiCad 9.0.9 Python environment as PCB_PYTHON, the matching executable as KICAD and the pinned EasyEDA D6 STEP from `quiver.placement_study` as DIODE. Both KiCad and CAD Python environments need the project installed. Use fresh output directories.

```sh
JOBS=6 bash verification/combined-build.sh "$RUN" "$DIODE" "$PCB_PYTHON" "$KICAD" build/combined-trial profiles/combined.json
```

The build returns 1 for the recorded overlap. Inspect the log, completed viewer, CAD, sheets and summary before using any output. An interrupted scan was resumed locally from the serialized placed bodies. All 3,240 pairs were checked again. The standard scan found one overlapping pair, 3320 against 3410, totaling 1,042.512 mm³ in 17 regions. The packer allows up to 0.00005 mm³ numerical variation per interference volume after BREP serialization. Pair identities and region boxes must match. The full STEP is separate from the kit. Its root contains 81 product instances. Check the SHA256SUMS files after extraction.

To customize the assembly, copy `profiles/combined.json` and the five files it names together. Edit the adjacent JSON files and use the copy as the final argument. The 3320 cut drives the generated artwork. Main-board changes remain a revision-locked trial. The trial BOM omits original prices for changed entries. The standalone GNSS tray takes its own `--recipe` argument in `quiver.backup_tray`. If a design moves the hard-coded interface datums, revisit the measurement definitions before interpreting its results. The reviewed package command checks the recorded configuration and geometry. Use the individual build outputs to inspect new variants.

The following commands require the optional quadratic dependencies in `src/pyproject.toml`, ngspice 42, the pinned ArduPilot checkout, the isolated host build from `verification/archive-sim.sh` and the toolchains described in `verification/firmware-build/README.md`. Set RIB to the previous rib assembly and SITL_BUILD to the reviewed host build. Use a new directory for results. The fine quadratic runs each used roughly 16 GiB of resident memory here.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
mkdir build/combined-results
for id in 0 7; do
    folder="$RIB"
    if test "$id" = 7; then folder=build/combined-trial/cad; fi
    for level in coarse medium fine; do
        for order in 1 2; do
            if test "$level-$order" = fine-1; then continue; fi
            python -m quiver.seat_contact "$folder" "$level" "$order" "build/combined-results/r$id-$level-$order.json" || exit 1
        done
    done
done
python -m quiver.inrush "$NGSPICE" build/combined-results/charge
python -m quiver.decision_trace build/combined-results/consumers.csv
bash verification/standby-sim.sh "$SITL_BUILD" build/combined-results/standby.json
bash verification/firmware-build/check-vectors.sh build/combined-results/vectors.json
```

Compare raw outputs to the files in `verification/combined`. The `--collect` switch refreshes derived CSVs from those files. Review fresh results before replacing any records. The package and browser check use the recorded study, Playwright and the Chromium package described in `verification/desk-check.mjs`.

```sh
d=build/combined-trial
python -m quiver.combined_package "$d/cad" "$d/boards" "$d/sheets" "$d/tray" build/combined-kit
node verification/combined-check.mjs build/combined-kit/index.html build/combined-check.png "$BROWSER_PACKAGES"
```
