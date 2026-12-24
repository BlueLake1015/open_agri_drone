# PT3 verification record

**[Design trials and engineering handover](DIGITAL_BATCH.md)** · Compare 13 ribs, joint opening, thermal response, wiring faults and the revised J53 signal routing. The latest battery trial still has one board-to-pack conflict. Manufacturing and operation remain on hold.

**[Battery connector board trial](BATTERY_EDGE.md)** · The separate 3320
outline clears the board substrate in CAD. Both guides and twelve connector
columns still overlap the pack model. Manufacturing and operation remain on hold.

**[Battery bay trial](BATTERY_BAY.md)** · The separate editable mount and
cover clear both printed-part overlaps in the full scan. The battery board
still interferes with the pack. A local check found a contact at J9 P2
missing from the standard scan. Manufacturing and operation remain on hold.

**[Offline studies and local CAD](OFFLINE.md)** · The Studies tab covers
110 editable cylinders, the alternative 2131 spacer, plate and power
models, and eight disarmed simulator configurations. Use the updated
desktop for profile ZIP exports. Its reference assembly retains three battery conflicts.

**[Design handover](HANDOVER.md)** · The independent margin study retains all
three battery conflicts. The disarmed simulator returned all 280 archived
names after selected groups loaded. The desk includes named drafts,
24 additional dimension sheets and the P26–P73 review records.
Manufacturing and operation remain on hold.

**[Offline engineering desk](DESK.md)** · Open the generated `index.html`
to configure profiles and review the 3D assembly, 31 nominal sheets, 108
partial mass cases, purchasing, service records and application questions.
The clearance snapshot still has three battery conflicts. The two arm and
two guide gaps are below 0.05 mm. The enclosure contacts the cover.

**[Clearance study](CLEARANCE.md) · HOLD for manufacture and operation.**
The separate trial has three remaining overlapping pairs, all involving
the battery. Its mass scenario covers 65 of 81 instances. The native PCB
comparison passed ERC and DRC with no warnings. The original boards and
fastener list remain active. See the study for assumptions and repeat commands.

Local review on 21–22 December 2026 against Arrow commit
[`0369b57`](https://github.com/Arrow-air/project-quiver/tree/0369b5709471519e26dd1567eeefb281d13db6d1).
This is a development snapshot. No aircraft, physical board, radio or farm
trial was used. The upstream main, battery and carrier Gerbers predate these edits.

The [interface study](INTERFACES.md) adds a controlled mechanical comparison,
seven PCB component checks, a reduced plate model, circuit sweeps, disarmed
desktop simulation and an inspection package. [Validation](VALIDATION.md)
requires further hardware and application evidence.

The [mount and parameter review](DETAIL_REVIEW.md) identifies the beam
contacts, reconciles the assembly fastener counts and checks multicopter
metadata. It includes the bottom spacer sketch results.

The [seating and wiring review](SEATING.md) covers CAD registration,
print sensitivity, harness conductor checks and firmware documentation audit.

See the [combined design review](DIGITAL_REVIEW.md) for the later assembly,
component checks, firmware tests and isolated plate studies. The comparisons
below retain the previous profile results for traceability.

## Board checks

KiCad 9.0.9 found **zero errors and seven warnings** on the four source projects.
The separate missing-courtyard check found **five projected errors**.
The [original rules](upstream/rules.csv) and [original library messages](upstream/libraries.csv)
record six errors and 789 warnings. The [current rules](rules.csv) and
[current library messages](libraries.csv) retain all remaining categories.

| Board | Errors before → after | ERC warnings | DRC warnings | Pins checked |
| --- | ---: | ---: | ---: | ---: |
| Attachment interface | 2 → 0 | 0 | 0 | 32 |
| Battery | 0 → 0 | 0 | 0 | 268 |
| Flight-controller carrier | 0 → 0 | 0 | 0 | 414 |
| Main | 4 → 0 | 0 | 7 | 842 |
| **Total** | **6 → 0** | **0** | **7** | **1556** |

- **Main PCB.** Reduced the radius of four rounded trace corners to 0.36 mm
  and moved the adjacent segment endpoints to retain tangency. Track widths,
  layer assignments and the configured 0.20 mm minimum clearance stayed
  unchanged. A separate KiCad zone refill on a temporary copy also passed
  error checks. Historical manufacturing files were left untouched.
- **Interface.** The schematic now models the external supply and return
  using two power flags, following the [system description](../docs/Engineering-Reports/Dev-Kit-Engineering-Report.md#attachment-interface-pcb)
  and [connector documentation](../task-grant-bounty/pt3/electronics/0003-Attachment-Interface-PCB/README.md#pinout).
  This is a schematic assumption about the airframe side. It requires
  physical confirmation. A text legend replaces conflicting local CAN aliases.
  No rule was downgraded or excluded.
- **Connectivity.** The [baseline](connectivity.json) was computed from
  KiCad XML exports of the four unmodified upstream schematics. Sorted triples
  of net name, component reference and pin number match for all 1,556 pins.
  No unconnected items or schematic parity issues were reported. This
  comparison does not check electrical limits or signal integrity.
- **Libraries.** Restored 81 symbols from the cached schematic definitions
  and 72 footprints via KiCad 9's PCB library writer. The first reference
  in lexical order supplied each missing footprint within each board.
  Names and source references are in [recovered.csv](recovered.csv).
  The battery project uses its own cached definitions in place of its
  missing EasyEDA archive. The original vendor libraries were unavailable.
  Existing accessible libraries were preserved. One absolute workstation
  model path was omitted from the recovered connector footprint.

### Changes since the 215-warning review

- The attachment schematic and both corresponding local libraries now
  describe the connector and individual contacts as passive. Matching
  pin, wire and label positions were aligned with the schematic grid.
  This resolved 24 pin-type and 40 endpoint warnings.
- Replaced four-line fabrication and courtyard boxes with equivalent
  KiCad rectangles on 100 resistor and capacitor footprints. Bounds,
  stroke widths and layers were preserved. No library was substituted.
- Adjusted the affected silkscreen text sizes and used KiCad's built-in
  lettering to avoid overlaps and clipping. The eight warnings cleared.
  Other text still triggered font substitutions for Arial and Karla.
- The four PCB files were compared against the pre-edit working copies.
  After excluding board silkscreen text and footprint fabrication and
  courtyard line or rectangle graphics, the files matched. Pad, mask,
  track and drill definitions were unchanged during this pass.

### Changes since the 43-warning review

- Battery Q1 and Q9 now have 5.80 × 7.50 mm rectangular courtyards on
  B.CrtYd, mirrored from the local F.CrtYd definition. This design choice
  encloses the 5.26 × 6.25 mm maximum package dimensions in the
  [Vishay SiR570DP drawing, page 7](https://www.vishay.com/docs/78218/sir570dp.pdf#page=7)
  and the existing 7 mm pad span. The source layout change consists of
  two graphical rectangles. No production layers were edited.
- The active main schematic library now uses a native KiCad 9 symbol
  export of the original EasyEDA archive. The archive is retained and
  still supplies the footprints. The C19 symbol matches the embedded
  definition after removing the library prefix and one indentation level.
  To regenerate the library in a scratch directory, run
  `kicad-cli sym upgrade --force -o EasyEDA_Lib.kicad_sym path/to/EasyEDA_Lib.elibz`.
- Across 16 Phoenix Contact headers, the original layouts specify
  `F&B.Cu` for the two non-plated locating holes. KiCad's library writer
  expanded these to `*.Cu` during recovery. Four project-local library
  files now retain the original layer sets. The board holes and pads
  are unchanged. The earlier serialized pad comparison missed this
  difference. The updated audit compares layer sets before serialization
  and tests read the raw layout and library definitions.
- The [1778719](https://www.phoenixcontact.com/en-us/products/pcb-header-ptsm-05-4-hv-25-smd-wh-r44-1778719?type=pdf#page=6)
  and [1778735](https://www.phoenixcontact.com/en-us/products/pcb-header-ptsm-05-6-hv-25-smd-wh-r44-1778735?type=pdf#page=6)
  drawings give 2.5 mm pitch and locating-pin separation equal to contact
  span plus 2.8 mm. Tests check the 10.3 and 15.3 mm separations and
  retain the project's 1 mm holes. These checks cover selected dimensions.
  They do not establish solderability, polarity or physical fit.

### Expanded component and wiring checks

Restored fabrication graphics and rectangular courtyards on 17 main
board footprints from the active library. Fifteen library warnings
cleared. A comparison excluding only fabrication, courtyard and User.2
and User.3 drawing graphics matched the previous layout. No pads,
tracks, paste, mask or silkscreen changed. For battery JP3 the schematic
symbol, layout description and two front copper bridges already indicated
a bridged jumper. Its open-state value label was inconsistent. Both
editable files now use the bridged value. Pin membership remains unchanged.
The label correction does not establish the as-built jumper state.

**The source board rule count alone misses five spacing conflicts.**
For the remaining front-side EasyEDA footprints without courtyards, the
audit creates a temporary main board with the missing rectangular outlines
from KiCad's native export of the project library. The separate DRC
[reports five errors](courtyards.json) between C19 and Z1, C12 and LED3,
LED3 and U4, D6 and F7, and J17 and J53. No spacing rule or outline
was reduced. Treat these pairs as unresolved until the actual packages
and the surrounding layout are reviewed. The overlay checks rectangular
front-side EasyEDA courtyards only.

### Main-board spacing trial

The [trial](main-spacing.json) is a separate editable KiCad project.
It restores all five missing front courtyards, adds fabrication graphics,
moves C19, Z1, LED3, F5, D6, F7 and J53, and preserves the LED3 reference
position. It adjusts the R23–LED3 track and its tangent arc, preserves
the pad definitions, refills zones
and rechecks schematic connectivity and parity. KiCad 9.0.9 found **zero
errors**, no unconnected items or parity differences, and three library
warnings on C9, C10 and C12. No rule was relaxed.

Run the following with KiCad 9 Python bindings and the project dependencies
in the same environment. Choose a new output directory. In this workspace
use `build/review/pcbpy` in place of `python` and append
`--cli build/kicad-toolchain/cli`.

```sh
python -m quiver.board_spacing --output build/main-spacing
```

Open the project under `main_pcb/`. Compare `original.step` and
`candidate.step` alongside `drc.json` and `spacing.json`.
The board-only models have 129 openings, identical bounds and zero measured
volume difference in either direction. The generator compares 118 drilled
footprint pads, including non-plated holes, before accepting the trial.
A separate KiCad 9.0.9 export using the plot datum produced identical
plated and non-plated Excellon commands after removing comment lines.
The files contained 892 plated and 32 non-plated coordinate records.
These counts include operations outside the footprint pad comparison.
The previous report incorrectly classified J53 as drilled. Its footprint
has six surface-mount pads. The previous trial moved C12's two holes.
This trial leaves C12 fixed and moves F5 to make room for LED3. The active
board is unchanged. Check the revised trace, connector engagement, populated
component models and package margins before considering adoption.

### Component codes

The [inventory](components.csv) joins 324 schematic references to the
historical production lists. Of these, 217 have matching value and
footprint text, 87 differ in footprint text and 13 differ in both
fields. The 13 value differences are capitalization changes. All 100
footprint differences share the nominal 0603 or 0805 case code. This
does not prove an equivalent land pattern. Seven schematic-only solder
jumpers are absent from the order files.

The audit recognizes manufacturer names on 200 references, part-number
candidates on 218 and supplier codes on 196. Thirteen Mouser fields
contained only the placeholder `N/A` and are excluded. The `mpn_field` column
preserves the source field, including less specific `Part` entries.
Of 34 populated historical LCSC fields, 23 match part-number text and
11 match supplier-code text. The original strings are retained.

### Purchasing review

The [sourcing report](sourcing.csv) separates all 324 references into four groups.
The [candidate list](../bom/pcb-candidates.csv) records manufacturer or distributor
links and nominal specifications. The audit works offline. Run the board review
again after editing the list or schematic. Quantities in this report are counts
of references on one of each board type. Three attachment boards are used.

| Group | References | Decision |
| --- | ---: | --- |
| Source field | 207 | Retain existing identifiers. Aliases, manufacturer identity and ratings still need verification. |
| Candidate | 89 | Evaluate the listed parts against the circuit, mechanical envelope and actual land pattern. |
| Board feature | 27 | Seven solder jumpers, ten test pads and ten attachment contact pads have no separate purchase line. |
| Hold | 1 | Resolve the intended value of main-board R8 before ordering. |

Of the 106 rows with no source MPN, 17 are board features and 89 have candidates.
The ten attachment contact pads already carried a part field in the schematic.
Candidates include 39 battery, 26 carrier, 23 main and one attachment reference.
The [candidate totals](candidate-totals.csv) group these into 24 distinct
part numbers and 91 possible placements across the installed boards. They
exclude spares, existing source fields, board features and R8. Use these
counts for evaluation only. The 0805 matches use a limited set of value aliases and exact footprint names.
Check applied voltage, power, pulse load, tolerance, temperature, DC bias and
effective capacitance before selecting parts. No candidate is order-approved.

**R8 conflict.** The schematic and historical BOM say 100 kΩ. Their code
[RC0805FR-0710KL](https://www.digikey.com/en/products/detail/yageo/RC0805FR-0710KL/727535)
identifies a 10 kΩ part. Six other main-board resistors use that code at 10 kΩ.
The report shows a [100 kΩ candidate](https://www.digikey.com/en/products/detail/yageo/RC0805FR-07100KL/730491)
for comparison. The intended value is unresolved. The original codes remain intact.

The [legacy field check](resistor-values.csv) compares the ten resistors
that carry an `ALTIUM_VALUE` field. R8 is the only conflict. Its retained
field reads 10K, while the visible value reads 100k. Both appear in the
[earlier schematic](https://github.com/Arrow-air/project-quiver/blob/d5cd969781d033a170f840f4c2a3a73bd9699e74/src/pcb/main_pcb/Quiver_PT3_Main_PCB.kicad_sch).
In the active netlist R8 links JP5-B to IC1-SDO. JP5 is shown open.
The historical data cannot resolve which value was fitted or intended.

**Battery J9 and J10.** The [Molex 46437 series](https://www.molex.com/en-us/products/series-chart/46437)
identifies 46437-9206 as a six-circuit press-fit plug.
[Drawing SD-46437-9000](https://www.molex.com/content/dam/molex/molex-dot-com/products/automated/en-us/salesdrawingpdf/464/46437/464379210_sd.pdf)
shows 60 holes per plug and a plated hole diameter of 1.02 ± 0.05 mm.
The [layout audit](battery-drills.csv) found ten drilled pads per contact
and 1.20 mm nominal drill entries for all 120 holes. After removing translation,
both hole grids reproduce the drawing's relative spacing within 0.000009 mm.
The code checks all 60 positions per footprint by contact number, allowing
0.0001 mm for coordinate rounding. This only tests nominal spacing. It cannot
establish registration to the board edge or manufacturing tolerance.
The nominal board thickness
is 1.60 mm against a 1.58 mm minimum. Confirm finished board and hole tolerances
and review the guide hardware, plating process and manual soldering proposal
with the supplier and fabricator. The [assembly guide](../docs/Manufacturing/PCB-Assembly-Guides/BC-PCB.md)
now holds fabrication and assembly. No drill or copper changes were made.

### Battery drill history

`python -m quiver.drill_history --cli build/kicad-toolchain/cli` compares a
temporary metric plated drill export against both archived revisions at
the active plot datum. Omit the CLI override on a system installation.
The [four comparisons](drill-history.csv) use coordinates, independently
of tool numbering. All 120 J9/J10 positions are shared. V1.2 specifies
1.10 mm, V1.3 and the current export specify 1.20 mm. All 632 plated
drill locations and diameters in V1.3 match the fresh export. This does
not validate any other artwork or establish a finished diameter.

[Molex PS-46436-100 section 7.1](https://www.molex.com/content/dam/molex/molex-dot-com/products/automated/en-us/productspecificationpdf/464/46436/PS-46436-100-001.pdf#page=17)
lists a 1.15 mm reference drill and separate finished sizes for tin over
copper (1.02 ± 0.05 mm) and OSP (1.04 ± 0.05 mm). The KiCad stack-up
lists the finish as `None`. The [drill report](battery-drills.csv) compares
nominal entries to both ranges as a screening step. No production process
or plating allowance is assumed. The proposed guide donor resolves to
[Molex 464379301](https://www.molex.com/en-us/products/part-detail/464379301),
a one-circuit plug with guides. The proposed custom combination still
needs mechanical review.

### Metadata and library corrections

- Restored the unrotated D5 and J9 coordinates in the two recovered main-board
  footprint libraries. The previous D3 and J15 exports from rotated placements
  introduced one-nanometre rounding differences. KiCad now accepts all placed
  copies. No installed pad coordinates changed.
- Replaced eight unrelated Phoenix Contact datasheet links and populated three
  empty links for the [JST SM04B-GHS-TB](https://www.jst-mfg.com/product/pdf/eng/eGH.pdf).
  Eight existing height fields now use the 4.25 mm nominal
  [insulator height](https://www.digikey.com/en/products/detail/jst-sales-america-inc/SM04B-GHS-TB-LF-SN/807788).
  Clearance with the cable installed still needs review.
- Battery R15 and R16 use the [Bourns PWR163 family sheet](https://www.bourns.com/docs/Product-Datasheets/PWR163.pdf)
  and tags matching the schematic's 33R0F value. The inherited datasheet fields
  named a different part. The metadata edits changed layout file hashes only
  outside the physical geometry. All four netlist comparisons still match.

### Harness checks

The [harness inventory](harness.csv) covers all 28 IDs. A second
[pin comparison](harness-pins.csv) records 127 contact rows for
HAR-0001 through HAR-0026. HAR-0027 is external and HAR-0028 uses
premade SMA leads. The audit binds shared tables by reference, expands
split destinations, and compares source labels and both ends of the
ten battery-to-main and 36 main-to-attachment contact rows against the KiCad XML exports.
Each attachment route now explicitly names J1. The [12-way header](https://www.molex.com/en-us/products/series-chart/207760)
and [cable housing](https://www.molex.com/en-us/products/part-detail/2045231201)
are identified separately. All three tables enumerate J1 contacts 1 through 12.
There are 21 exact destination labels and 15 differing labels on those three
routes. In particular, both side harnesses mark the two leads to J1 contacts 2
and 4 unused while the attachment schematic joins them on 12VSW. The bottom
table names that net. Confirm the intended site-specific use and orientation.
The remaining differences include supply names, CAN and FMU channels. Grouped
sections share documentation flags. External contacts remain unverified.

**21 harness IDs need review.** Adding two HM30 signal connector holds
increased the count from 19. Of 127 source contacts, 96 have matching
labels, eight are generic, seven are marked unused and 16 have different
labels. Both J14 rows now record schematic P/N names without asserting
a mapping to the old numeric cable contacts. Cable color, length, connector
identity and orientation remain unverified.

The [Main_PCB wire-data tab](https://docs.google.com/spreadsheets/d/1U9Jd1zW-IGLvGdLw63Ius3nsfnPE6wN_-VjMNnLCjd8/edit#gid=2139598833)
and [BC_PCB tab](https://docs.google.com/spreadsheets/d/1U9Jd1zW-IGLvGdLw63Ius3nsfnPE6wN_-VjMNnLCjd8/edit#gid=1237259679)
were consulted on 22 December. These are mutable references. The automated
checks use local records, the guide and exported schematics. They do
not contact the spreadsheet or vendor sites.

| Source rows | Review outcome |
| --- | --- |
| Main 2–20 | Corrected the J20 board labels and J36/J41 headings. Confirm J20 device contacts, J35 CAN bus and polarity, and J41 transmit/receive direction. |
| Main 21–28 | J7 and J9 have reversed supply and ground order between wire data and schematic. Both navigation cables remain on hold. |
| Main 57–74 | Corrected repeated HM30 UART and SBUS entries, the U5 LiDAR heading and J49 CAN labels. J14 now uses P/N in the board-side inventory. Radar destination numbering is unconfirmed. |
| Main 81–90 and 107–126 | Separated the side and bottom board channel labels. Check shared contacts and Ethernet signal naming. |
| Main 127–154 | The ESC guide repeats destination pin 1. Check both device connections and channel numbering. |
| Battery 2–15 | Verify pushbutton nets, different CAN bus numbers in the sheet, and SSR signal aliases against the installed revision. |

### Device references and conflicting drawings

The [endpoint comparison](endpoints.csv) covers 57 rows in eleven harnesses.
It compares the published contact roles against the board nets at the
numbers in the draft guide. A role match cannot verify a cable. Retain
the hold when a drawing, device selection or connector view is disputed.

- [SIYI HM30 manual, air unit diagram](https://res.siyi.biz/oss/other/2026/11/17/HM30_User_Manual_v1_8_f2c6af06.pdf#page=19).
  For J15 and J17, 14 rows compare both possible reading orders of the
  seven diagram positions. The right-to-left interpretation agrees with
  the draft roles. Neither interpretation establishes contact numbering,
  cable continuity or the installed device view. Both harnesses stay on hold.
- The original HAR-021 and HAR-022 drawings reverse the order of the four
  J7 and J9 board labels. The corrected tables use KiCad labels.
  [Holybro's NEO-F9P CAN 1 table](https://docs.holybro.com/gps-and-rtk-system/h-rtk-neo-f9p-series-rm3100-compass/neo-f9p-module-pinout)
  matches J7 for the selected SKU. Here4 or another device selection
  cannot inherit this evidence. [Mateksys](https://www.mateksys.com/?portfolio=m9n-g4-3100)
  marks the backup receiver end of life. Its contact numbering remains open.
- [CubePilot's CubeNode ETH definitions](https://github.com/CubePilot/cubepilot-docs/blob/master/cubenode/cubenode-eth/specifications.md)
  match J35 CAN roles. J36 Ethernet pair assignment is unconfirmed.
  The proposed J41 contact numbering pairs four identical serial roles.
  Confirm the actual port directions and cable mapping before use.
- [Phoenix Contact's 1814948 mating list](https://www.phoenixcontact.com/en-us/products/pcb-header-ptsm-05-5-hh0-25-smd-wh-r32-1814948)
  confirms plug 1704858 on the main board. The ESC drawing duplicates
  destination contact 1. Device-side contacts have no verified assignments.

No harness is cleared for fabrication. Verify connector views, mating
contacts, splices, wire ratings, lengths and continuity independently.

### Remaining warnings

All seven [remaining warnings](findings.csv) are main PCB footprint mismatches.
Review the original device and package drawings before changing these
definitions. No revised production files have been released.

### Pad comparison

The [pad comparison](pads.csv) covers all seven footprint warnings and 22
board pads. After KiCad 9.0.9 serialized both sides in local coordinates,
four footprint pairs had identical pad blocks apart from UUIDs and ordering.
For the other three pairs the maximum per-axis difference was 1 nm in pad
position. None of the compared pad blocks differed in hole size, layer
selection, pad shape or rotation.

This comparison is specific to the project libraries and KiCad exporter.
It excludes footprint-wide overrides, drawing layers and 3D models. A
recovered library can share a common source with the layout. The result
cannot verify the vendor's dimensions or clear the seven outstanding warnings.

After the base board review, run
`python3 src/quiver/footprint_review.py` with KiCad 9's `pcbnew` Python
bindings available. In this workspace the private wrapper is
`build/review/pcbpy src/quiver/footprint_review.py`. The output is
`build/board-audit/pads.csv`. The script reads only the base projects and
writes temporary library copies for comparison. Regenerate the base
findings after a board change before comparing its pads.

### Repeat the review

Run `python -m quiver.board_review` with KiCad 9 and its standard libraries
installed. In this workspace use the private installation with
`python -m quiver.board_review --cli build/kicad-toolchain/cli`.
The command writes eight rule reports, four XML netlists, CSV inventories
and a summary in `build/board-audit/`. Exit 1 indicates source or projected errors,
changed connectivity, harness flags, battery drill flags, legacy resistor conflicts or sourcing conflicts. Exit 2 indicates an incomplete run. Inspect console
messages for library and font problems. Failed runs can leave earlier reports
on disk. The [Python source tests](../src/tests/test_pcb_sources.py) also
check component quantities, designators, placement exceptions and recovered
library files.

## Board fit

The [Dev-Kit results](board-fit/devkit/substrates.csv) compare each
KiCad 9.0.9 board-only STEP with the substrate inside the corresponding
assembly model. Board 3330 is embedded in 3310. The comparison uses
[fixed translations](../bom/compatibility.yaml) from the KiCad export
origin to the assembly STEP coordinates. It checks bounds, internal
opening counts and volumes on both sides of the solid intersection.
The allowances are 0.0001 mm for bounds and projected hole alignment,
and 0.001 mm³ for the sum of the two substrate differences or each
board/support overlap sum. These allowances handle numerical noise in
file translation and solid operations. Physical tolerances remain open.

| Board | Layout substrate in mm | Openings | Original assembly |
| --- | --- | ---: | --- |
| 3310 | 235.1 × 213.682728 × 1.51 | 129 | Matches |
| 3320 | 172.2 × 91.85 × 1.51 | 161 | Matches |
| 3330 | 70 × 60 × 1.51 | 8 | Matches |
| 3331 | 23.5 × 15.8 × 1.11 | 14 | Differs. Model measures 24 × 16 × 1.51 with four openings. |

The thicknesses are those of the exported solid. For example, 3331 has
a 1.2 mm nominal stack and a 1.11 mm substrate in the KiCad export.
The checks exclude via drilling, copper, mask, graphics and component
placement from the substrate comparison.

### Spacer stack

The [reference check](spacers/reference.csv) compares four corner bore
centers at both ends of each spacer with the mating frame and plate.
A one-to-one assignment minimizes the largest 3D separation. All three
frame ends align. The bottom 2112 plate is 0.0804276 mm off at the
2131 spacer even after the V1.4 board is aligned to the plate.

In the separate [spacer trial](../profiles/spacers/profile.yaml), the
bottom plate and PCB move together by +0.0804 mm in Y. The trial also
uses 32 mm side and 28 mm bottom depths to exercise the coupled poses.
The [three stacks](spacers/trial.csv) have maximum rim error 0.0000363 mm
and [all 18 PCB/support checks](spacers/mounts.csv) pass. This uses the
existing 0.0001 mm numerical tolerance. The assessment does not establish
a fastener clearance, thread engagement, joint strength, or assembly-wide
clearance for the changed depths. The reference assembly remains unchanged.

### Attachment interface

Each populated 3331 model is checked against all three spacers and all
three plates. Solid pairs with overlapping bounding boxes are intersected
and their volumes summed for each board/support pair. A zero sum permits
face contact. For the mating 2112 plate, the four 2 mm hole axes are
projected into the board plane and matched one-to-one to minimize the
largest separation. The [reference poses](board-fit/devkit/mounts.csv)
fail both tests. Substituting V1.4 alone leaves 8.7232 mm³ of overlap on
each side.

| Site | Original overlap in mm³ | Original hole offset in mm | V1.4 with offsets, overlap in mm³ | V1.4 with offsets, hole offset in mm |
| --- | ---: | ---: | ---: | ---: |
| Right | 21.3827 | 0.88213 | 0 | 0.0000283 |
| Left | 21.3827 | 0.88213 | 0 | 0.0000283 |
| Bottom | 1.9433 | 0.08043 | 0 | 0.0000283 |

The [candidate profile](../profiles/interface-v14/profile.yaml) selects
the existing V1.4 STEP and moves only within the mounting planes. Its
[substrates](board-fit/interface-v14/substrates.csv) and [18 support
checks](board-fit/interface-v14/mounts.csv) pass the numerical criteria.
The geometry review cannot establish fastener fit, connector engagement,
material tolerances or clearances to other parts of the aircraft.
No reference placement or fabrication file was changed.

Repeat the [two profile builds](../profiles/README.md#board-fit-and-interference)
and inspect each run's `review.md`. The V1.4 profile passes the geometry checks.
Both documented commands return 1 because the first includes the board
and harness audit and the second uses the older interface model.

## Mechanical review

The [mechanical exporter](../src/manufacturing/README.md) checked four DXFs
and twelve meshes. The [inventory](parts.csv) records both GNSS variants.
Review [the special handling for 2311, 2321 and 2412](../src/printing/README.md)
before using the results. The enclosure repair is a separate candidate.
Assembly tests still use the original STEP files.

### Frame geometry

The [frame profile](../profiles/frame/README.md) rebuilds the three plates
and three hollow sections from editable sketches. Its full assembly
export completed with a warning about colour on compound parts. The
[regression tests](../src/tests/test_frame.py) compare the reimported
STEP solids with the reference volumes, areas and individual face centres
of mass and areas. The 12 beam views passed DXF checks. These are geometric
comparisons, without structural analysis or build tolerances.

## Whole-assembly review

Start with the [repaired profile](#repaired-mechanical-profile) for the latest
results and [open items](OPEN_ITEMS.md) for the remaining work.

### Original mechanical-review profile

The [mechanical-review profile](../profiles/mechanical-review/profile.yaml)
uses the V1.4 interface and regenerated 2412 cap. The
[static scan](mechanical-review/interference/summary.json) checked
3,240 pairs across 81 distinct placed instances.
Bounding boxes ruled out 3,043 pairs. The
[remaining 197 pairs](mechanical-review/interference/pairs.csv)
include **30 with measured overlap** and **31 incomplete checks**.
There were 3 pairs in both groups, leaving 58 pairs for review.
The scan returned 1 because these findings are open. The earlier electrical review predates the courtyard projection and
harness checks documented above.

| Pair to review | Sum of measured intersections in mm³ | Interpretation |
| --- | ---: | --- |
| Battery 3410 and PCB cover 2313 | 904.25 | Partial. A battery solid failed validation. |
| Battery 3410 and mount 2312 | 664.53 | Partial for the same reason. |
| GNSS mount 2331 and PCB stack 3310 | 555.07 | Inspect the carrier region in the stack. |
| Battery 3410 and battery board 3320 | 32.52 | Partial. Inspect the connector area. |

The cap regenerated as a valid solid and passed mesh checks. Its
intersection with the enclosure shell measured zero. Each hinge showed
about 0.008 mm³ of overlap with the cap. This small result needs a
tolerance review. The cap remains an opt-in candidate.

The scan sums intersections above zero for solid pairs and flags an
instance pair above 0.001 mm³. An invalid solid or failed Boolean
operation makes a comparison incomplete even when another pair of solids
overlaps. In particular, the lower plate and all four landing gear adapters
had failed intersections. Invalid geometry also affected the altimeter
and the cap-to-LiDAR comparisons. Checks use the in-memory assembly, including its existing
simplifications of vendor models. An exploratory BREP round trip changed
some near-contact results and validity flags. The recorded values are
specific to the direct import with the pinned dependencies.

No fasteners, wires, or small components absent from the model are
inferred. The model omits some components within the main and battery
board assemblies. No dynamic clearance or physical fit is implied.

### Partial mass and centroid

The [mass inventory](mechanical-review/mass/instances.csv) covers 20 of
81 modeled instances. The aluminum plates and beams, carbon tubes and
copper busbars total about 2.253 kg under the
[material assumptions](../bom/materials.yaml). The subset's
[centroid](mechanical-review/mass/summary.json) is approximately
(0.00, 1.53, −113.16) mm in assembly coordinates. The other 61 instances
and BOM items without separate geometry are excluded. Whole-aircraft mass
and balance remain unknown for this profile.

### Repaired mechanical profile

The [fit-review configuration](../profiles/fit-review/profile.yaml)
keeps the previous review separate. The [repair record](fit-review/repairs.csv)
identifies the exact inputs. The battery repair removes a zero-volume
fragment, reconstructs the damaged spline surface and closes a small
three-edge opening. The LiDAR repair rebuilds a damaged patch along its
outer rim and retains the closed shell. The radar housing is partitioned
into two nonoverlapping solids at X = 45 mm in its local frame, preserving
its internal voids. Each model is checked after binary BREP reimport.
Allowed total volume change is 0.06 mm³ per model, with the six bounding
limits checked to 0.001 mm. Original supplier files are untouched.

The F9P mounting feet and the 3310 and 3330 substrates share four
3.2 mm holes at X = ±26 and Y = ±18.75 mm. A −5.09 mm translation seats
the mount on the 28.11 mm upper surface of the main substrate instead of
inside the carrier. The receiver follows it. A nominal 0.19 mm remains
between the foot tops and carrier underside. The four lower-plate
adapters are seated to the Z = −125 mm plane, a correction of about
0.000014 mm. The review now also derives tube centers 200 mm along
the adapter axes and joint centers 420 mm along those axes. The
cross-tubes and sleeves follow the joint centers. The largest adjustment
from the independently rounded tube and joint coordinates is under
0.00004 mm. This cleared six numerical intersections without changing
any part dimensions or the 0.001 mm³ threshold. Clamp engagement and
fastener stack-up are unverified.

The [repaired scan](fit-review/summary.json) evaluated all 3,240 instance
pairs with **zero incomplete comparisons**. The box filter separated
3,042 pairs. Of the [198 candidates](fit-review/pairs.csv), 23 had
measured overlap above the numerical threshold. The earlier GNSS mount
intersection of 555.07 mm³ cleared. The cap-to-LiDAR and altimeter mount
checks completed with zero measured overlap. The adapter-to-lower-plate
and tube-to-joint checks completed without overlap. Zero calculated
overlap does not imply positive clearance.

| Largest remaining pairs | Measured overlap sum in mm³ |
| --- | ---: |
| 3410 battery and 2313 cover | 1,176.19 |
| 3410 battery and 3320 battery board | 1,050.90 |
| 3410 battery and 2312 mount | 664.53 |

The previous values for these battery pairs were partial. The additional
volume became measurable after repair. These results call for a supplier
model and stack-up review before changing the actual enclosure or board.
The static scan still returns 1 for the 23 outstanding findings. Neither
the reference nor the repaired model is cleared for production.

### Locating all 23 overlaps

We rechecked each pair that exceeded the threshold in the previous full
fit-review scan. All 23 pair volumes agree within 0.0000001 mm³. The
[54 intersection regions](fit-review/regions.csv) retain zero-based solid
indices, individual volumes and assembly-frame bounds. Each region is a
solid returned by a pairwise intersection. Adjacent regions can touch.
The offline report groups pairs by interface. Select an interface to inspect
the coordinates. None of the following classifications clears an overlap.

| Interface | Pairs | Regions | Evidence for review |
| --- | ---: | ---: | --- |
| Battery fit | 3 | 23 | Review the pack body and connector geometry separately. |
| Main board stack | 1 | 7 | All seven involve the printable adapter, solid 33. Check the lead lengths, board seating and underside clearance. |
| Beam and mount hardware | 2 | 2 | Mount solids 26 and 27 are screw models. Check engagement before changing the printed body. |
| Arm connector and cover | 2 | 2 | Mirrored intersections at the rear cover corners. Check both parts and placement. |
| Arm and motor | 4 | 4 | The same nominal overlap occurs at all four tube ends. Verify the joint fit and tolerances. |
| Battery board stack | 1 | 2 | Board solids 147 and 148 intersect the mount in two 0.003 mm Z bands. |
| Cover and enclosure | 1 | 1 | Check the right-side boundary near the threshold. |
| Sensor seating | 1 | 5 | Four narrow Y bands and one Z band, each at most 0.00005 mm thick. |
| Enclosure hinge | 4 | 4 | Four 0.00005 mm Y bands. Review the shared datum and hinge motion. |
| Propeller hub | 4 | 4 | Four 0.000047 mm Z bands. Verify the seating plane. |

The thin bands warrant a precision check. Their bounding dimensions do
not establish physical penetration or a manufacturing allowance.
The [nearest drilled pads](fit-review/mount-drills.csv) are PS2 pads 1–3
and U4 pads 5–8. The projected box centers fall within 0.001 mm of those
axes. The next closest drilled pad is over 2.5 mm away. This locates likely
leads without claiming the STEP supplier's component identity. Reproduce
from this profile with KiCad 9 bindings by adding
`--regions verification/fit-review/regions.csv` to the pad comparison command.
The tool uses the 3310 datum in `bom/compatibility.yaml` and the base layout.

### Converter lead trial

The [assembly guide](../docs/Manufacturing/Manufacturing-Guide.md) and
[engineering report](../docs/Engineering-Reports/Dev-Kit-Engineering-Report.md#pcb-vibration-isolation-mount)
describe trimmed converter leads. The reference model contains long tails.
The [lead profile](../profiles/README.md#converter-lead-trial) uses an
assumed 0.5 mm protrusion for only the seven overlapping leads. Each cut
must remove one solid and match the original cross-section and expected
removed volume. The 2311 body and all its hardware stay unchanged.

Across 52 candidate solid pairs the overlap decreased from
[3.2204794 mm³](lead-fit/reference.csv) to [zero](lead-fit/trial.csv)
with no incomplete comparisons. The seven [local distances](lead-fit/leads.csv)
range from 0.5 to 1.5 mm. The exported STEP reopened as 41 valid solids,
34 for the mount assembly and seven exposed ends. All distances agreed
within 0.00001 mm after reimport. The 23-pair full scan remains the
baseline. No complete scan of the lead trial was performed. The physical
solder, usable tail length, tolerances and isolation under load are unknown.

### Battery contact regions

The Fusion pose record identifies the imported pack as Tattu 4.0 30Ah v2.
[Grepow's table](https://www.grepow.com/blog/grepow-tattu-4-0-smart-battery-solution-for-agricultural-drones.html)
and the [Tattu brochure](https://www.genstattu.com/content/instock/Tattu-UAV-Product-Brochure.pdf)
give different widths for the 14S 30Ah 4.0 pack, 251 and 237 mm respectively.
The largest repaired solid spans about 251 mm in X. Neither listing identifies
the exact installed connector revision or gives the required mating surfaces.
Keep the supplier geometry review open.

The [focused scan](battery-fit/summary.csv) reproduced the full scan's
three largest pair totals to seven decimal places. They consist of 23
[intersection regions](battery-fit/contacts.csv). This count is independent
of the 23 open instance pairs across the entire aircraft. Indices refer to
the imported solids in this revision after repair and filtering.

| Component | Regions | Location in the pack model |
| --- | ---: | --- |
| 2312 mount | 1 | Solid 18, at the central connector area |
| 2313 cover | 3 | Two on main body 17 and one on solid 18 |
| 3320 assembly | 19 | Includes two regions on substrate solid 82 and others on component solids |

The independent STEP readback found 23 valid solids. Transfer changed the
largest per-file volume total by approximately 0.011 mm³. Use the in-memory
CSV measurements for comparison. The solids localize the issue without
assuming which part should change. Verify the actual pack, connector
revision and mating dimensions before changing the mount or cover.

### Mass and inertia study

The [mass study](../profiles/mass-study/profile.yaml) adds the upstream
engineering report's indicative component masses for eight modeled
items, including the 30 Ah pack. The [28 covered instances](mass-study/instances.csv)
total approximately 14.066 kg. The [summary](mass-study/summary.json)
reports their centroid and moment of inertia in assembly axes about
that centroid. Unit masses are spread uniformly over the modeled volumes
and shifted using the parallel-axis theorem. The 53 omitted CAD instances,
embedded components and additional parts outside the CAD inventory
prevent a whole-aircraft balance calculation. Moving internal parts,
infill and real mass distribution remain unmeasured.

### Plate fixture simulation

The [plate analysis](../profiles/README.md#plate-analysis-and-drawings)
used Gmsh 4.13.1 and scikit-fem 11.0.0. The reference plates received the
same artificial 0.01 mm extension, an assumed elastic modulus of 69,000 MPa
and Poisson ratio of 0.33. These are illustrative inputs, independent of
the supplier's actual material. A separate rectangular patch test checks
the analytical stress, displacement, force and strain energy.

| Plate | Coarse reaction (N) | Refined reaction (N) | Relative change |
| --- | ---: | ---: | ---: |
| [1111](plates/1111.json) | 389.57 | 389.25 | 0.083% |
| [1112](plates/1112.json) | 538.43 | 538.04 | 0.073% |
| [1113](plates/1113.json) | 624.87 | 622.00 | 0.461% |

Global reactions were relatively stable, while the peak element stresses
were more mesh-sensitive. No allowable load, failure margin, operating
condition or structural qualification follows from this fixture test.


## Separate teaching boards

The [passive electronics labs](../labs/electronics/README.md) include a
resistor ladder and a trimmer board. KiCad 9.0.9 found zero errors, warnings,
unconnected items or schematic parity issues on either design. The exported
netlists matched the independent pin maps and parts list. The fabrication
export checked all six Gerber layers and the drill count for each board.
Changing a single resistor value from 1 kΩ to 2 kΩ in a scratch copy caused
a schematic parity failure and blocked export. No hardware was manufactured.

The [passive circuit checks](bench-spice.csv) used KiCad XML and ngspice
42. All 14 simulated values matched the independent resistor calculations.
This is isolated bench simulation. The aircraft circuits have not been
simulated or validated by this exercise.

## Firmware evidence

[Quiver's firmware commit](https://github.com/Arrow-air/project-quiver/commit/793bd9dc6123c6d7a1cd2a9a6fe6028d48b32427)
contains an APJ package and an ABIN file. The [offline test](../src/tests/test_firmware_inventory.py)
compares their binary contents, reported revision, size and digest against
the [inventory](firmware.json). Both encode the same 1,644,188 bytes and
identify [ArduPilot revision 20622a39](https://github.com/ArduPilot/ardupilot/commit/20622a390035d439268cb40583b8fb62c033ed50).

[Holybro](https://docs.holybro.com/autopilot/pix32-v6/supported-firmware)
and [ArduPilot](https://ardupilot.org/copter/docs/common-holybro-pix32v6.html)
confirm that the Pix32 v6 on BOM line 3332 uses the Pixhawk6C target.
The archived payload reports `ArduCopter V4.8.0-dev (20622a39)`. The test
also checks the board ID, image space and hashes for both packages, four
parameter files and two scripts. The target name is consistent with the
controller. Two clean builds reproduced the archived image. The
[build recipe](firmware-build/README.md) records the exact target libraries,
the one-byte APJ formatting difference and the linker comparison. The native
unit tests run on the host. No firmware was installed on a controller.

### Upstream source checkout

The [source record](firmware-source.json) locks the Git tree, 15 direct
submodules, six nested submodules and two file identities from
[PR 31663](https://github.com/ArduPilot/ardupilot/pull/31663). The
`AP_Proximity_RPLidarA2.cpp` and `.h` files in the reported revision are
byte-identical to their counterparts in that PR at
[`9d340d1e`](https://github.com/ArduPilot/ardupilot/commit/9d340d1e8707836525166cfee22de230d2993a3a).
That observation does not establish how the binary was built.

The local checkout lives in the ignored `build/firmware-source/` folder.
Run `python -m quiver.firmware_source` to verify its revision, source tree,
module checkouts, clean Git status and driver identities offline. For a
fresh workspace, add `--fetch` to populate an absent directory using Git.
The tool refuses to overwrite an existing checkout. It never builds,
installs or executes the retrieved sources.

### Offline package comparison

Run `python -m quiver.firmware_compare path/to/candidate.apj` to distinguish
an exact package match from agreement of the decompressed images. A
nonidentical package returns 1, with differences reported separately for
the internal image, external image and metadata. The [independent comparison](firmware-build/result.json)
records both the raw Waf package and the archived JSON formatting. The
source tool rechecked the pinned checkout and all 21 submodules.

## Parts and learning checks

The 143-item Dev-Kit BOM passed validation. Its generated documents match
the YAML inputs. Availability, price, hardware compatibility and as-built
quantities remain unverified. The [labs](../labs/README.md) use synthetic
data and contain no Quiver flight measurements.

## Design profiles

The [profile tools](../profiles/README.md) leave master sources in place.
A separate Here4 test profile exercised all four copied board projects,
both busbar STEP files, a changed sleeve length and all three re-extruded
plates. The board results matched the base run. Its selected geometry
contained four DXFs and eleven STL files. This is a software regression
exercise. No engineering qualification is implied.

## Mount and enclosure trials

The [bore review](../src/printing/README.md#bore-review) tested changes on
2311, 2312, 2331, 2341 and 2411 together. All five regenerated bodies
passed reimport and mesh checks. The 2311 assembly BREP retained all 34
solids and its printable model contained only the adapter body. A separate
2333 trial passed native BREP and mesh checks. The experiments used scratch
profiles and left the reference dimensions unchanged.

## Python results

The suite collected 445 distinct cases. The Here4 and Holybro F9P assemblies
each passed 97 cases and skipped two pose records for the alternate
configuration. Another 246 cases passed with the optional FEA dependencies
available. The final resistor regression passed in a separate focused run.
The combined result was **441 passed, 4 skipped, 0 failed**.

KiCad, the two 2311–3310 fit checks and the STEP readback ran separately.
The original 3,240-pair scan, firmware comparison and fixture studies
are retained from earlier batches. The spacer and converter lead profiles
still need full assembly scans.
