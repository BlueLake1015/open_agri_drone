# PT3 verification record

Local review on 21 December 2026 against Arrow commit
[`0369b57`](https://github.com/Arrow-air/project-quiver/tree/0369b5709471519e26dd1567eeefb281d13db6d1).
This is a development snapshot. No aircraft, physical board, radio or farm
trial was used. The upstream main, battery and carrier Gerbers predate these edits.

## Board checks

KiCad 9.0.9 found **zero errors and 43 warnings** across four projects.
The [original rules](upstream/rules.csv) and [original library messages](upstream/libraries.csv)
record six errors and 789 warnings. The [current rules](rules.csv) and
[current library messages](libraries.csv) retain all remaining categories.

| Board | Errors before → after | ERC warnings | DRC warnings | Pins checked |
| --- | ---: | ---: | ---: | ---: |
| Attachment interface | 2 → 0 | 0 | 0 | 32 |
| Battery | 0 → 0 | 0 | 5 | 268 |
| Flight-controller carrier | 0 → 0 | 0 | 0 | 414 |
| Main | 4 → 0 | 1 | 37 | 842 |
| **Total** | **6 → 0** | **1** | **42** | **1556** |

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

### Remaining warnings

The [item-by-item list](findings.csv) identifies 40 footprint mismatches,
one symbol mismatch and two missing courtyards on battery board Q1 and Q9.
Review the original device and package drawings before changing these
definitions. No revised production files have been released.

### Pad comparison

The [pad comparison](pads.csv) covers all 40 footprint warnings and 218
board pads. After KiCad 9.0.9 serialized both sides in local coordinates,
29 footprint pairs had identical pad blocks apart from UUIDs and ordering.
For the other 11 pairs the maximum per-axis difference was 1 nm in pad
position. None of the compared pad blocks differed in hole size, layer
selection, pad shape or rotation.

This comparison is specific to the project libraries and KiCad exporter.
It excludes footprint-wide overrides, drawing layers and 3D models. A
recovered library can share a common source with the layout. The result
cannot verify the vendor's dimensions or clear the 43 outstanding warnings.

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
and a summary in `build/board-audit/`. Exit 1 indicates a rule error or
changed connectivity. Exit 2 indicates an incomplete run. Inspect console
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
and inspect each run's `review.md`. The reference run should return 1 and
the candidate should return 0. Electrical warnings remain visible in both.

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

## Separate teaching boards

The [passive electronics labs](../labs/electronics/README.md) include a
resistor ladder and a trimmer board. KiCad 9.0.9 found zero errors, warnings,
unconnected items or schematic parity issues on either design. The exported
netlists matched the independent pin maps and parts list. The fabrication
export checked all six Gerber layers and the drill count for each board.
Changing a single resistor value from 1 kΩ to 2 kΩ in a scratch copy caused
a schematic parity failure and blocked export. No hardware was manufactured.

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
controller. Reproducing this particular development image still requires
the exact source changes, configuration and compiler environment. No
firmware was installed or run.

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

The suite collected 352 cases. Both reference assembly partitions passed
97 cases each and skipped two placement records each for the alternate
configuration. The 154 remaining cases passed, including the 18 support
checks on the V1.4 profile. The combined result was **348 passed, 4 skipped,
0 failed**. The assembly partitions started before the optional offsets
were added. The three original board poses were rechecked with the final
placement code. The KiCad profile builds ran separately.
