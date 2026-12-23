# Customizing Quiver PT3

Start with [custom/profile.yaml](custom/profile.yaml). The master BOM and
original CAD and KiCad sources remain shared until you request an editable
copy. The reference commands without a profile still use the base design.

For a graphical editor and independent beam and plate sketches, open the
[frame profile](frame/README.md). Run `python -m quiver.variant editor frame`
to generate a standalone editor with the current profile data.

## Interface study

The [interface study](interface-study/profile.yaml) adds a separate tube
edge comparison, landing gear mass assumption and [beacon post sketch](interface-study/sketches/2341.json).
It leaves both inclined tabs and the slot geometry unchanged. Edit the
four post locations, bore diameters and shared height with
`python -m quiver.variant editor interface-study`. Use
`python -m quiver.variant sketch NAME 2341` to create the sketch in a
different profile. Do this before adding `post_height_mm: {"2341": 6}`.
A post edit does not move the beacon or other associated components.

The `arm_edge_mm` option applies a 45-degree outer edge to the motor end
and registers the length to the modeled stop. The study has no machining
or structural approval. Use `--joints` and `--interference` to recheck geometry.

The optional `--distribution` flag includes mass, printed geometry and
the grid study. It requires the four motor sets and S2L group definitions.
Its tensor cases are stored in `mass/distribution.json`. Changes to the
viewer are independent of these saved scenarios. See the [complete checks](../verification/INTERFACES.md).

## Seating and print study

The [seating profile](seating-review/profile.yaml) adds the two catalog hinge
masses and aligns nominal hinge, radar and hub faces. Run the
[seating checks](../verification/SEATING.md#repeat-the-checks) to generate
assembly.html with an editable core fill scenario, 13 contact pairs and
two joint reports. The `--print-budget` option implies `--parts`. It requires
the selected printed material to be PETG-CF. With `--interference`, use
`--jobs N` to spread the scan across N processes. One process is the default.
The `--joints` diagnostic is specific to the four observed arm contacts and
the pair of original hinge patterns. It stops on an unexpected topology.

## Combined review and offline 3D editor

```sh
python -m quiver.variant build integrated-review --viewer --interference --parts --board-fit --boards --cli kicad-cli
python -m quiver.variant build enclosure-review --parts
python -m quiver.variant editor enclosure-review
```

The combined command takes several minutes. Exit 1 indicates open findings.
Open `assembly.html` in the printed review directory using a browser with
WebGL 2 and gzip DecompressionStream support. No network connection is needed.
Select a pair or part, rotate by dragging and zoom with the wheel. The display
mesh uses a 0.05 mm coordinate grid. A notice identifies any faces that failed
to tessellate. Use the independent solid scan for numerical comparisons.
Omitting `--interference` disables the pair list. The viewer includes the mass
worksheet even without `--mass`.

Edit a unit mass to apply it to every instance of that part ID. Download
`profile.yaml` and place it in a copy of the profile folder before rebuilding.
The file uses JSON syntax accepted by the YAML loader. The browser only
previews a subtotal. The rebuild checks geometry and calculates the covered
subset's centroid and inertia. `mass-groups.yaml` adds a separate subtotal
for indivisible sets using their documented counts. Remove the corresponding
group before providing separate member masses. The calculator rejects overlap
and quantity changes. These groups have no assigned center or inertia.

The [enclosure example](enclosure-review/profile.yaml) edits the four
3.3 mm bores of the repaired cap to 3.4 mm for a separate CAD experiment.
It also includes a 3324 sketch. The heatsink drawing stays separate from
the populated battery-board STEP. Use `sketch NAME 3324` to create the
sketch elsewhere. These controls do not establish fit or thermal performance.
The [combined profile](integrated-review/profile.yaml) retains the original
cap diameters. Every parts export now includes `geometry/inspection.csv`.
Dimensions use original model axes and DXF coordinates. Tolerance and inspection
fields are blank and no row grants acceptance.

## First review

Run these commands from the repository root with the [environment](../START_HERE.md)
activated. The [workspace](../Quiver-PT3.code-workspace) also includes tasks
to list parts, copy editable sources and export the selected geometry.

```sh
python -m quiver.variant list custom
python -m quiver.variant build custom
```

Open the printed directory under `build/variants/custom/`. Each run gets a
new directory, so an older model cannot appear in a later BOM-only run.
Keep edits in `profiles/`. The `build/` directory is disposable.

| File | Contents |
| --- | --- |
| `review.md` | Summary of completed and skipped checks, with links to the current run's evidence |
| `profile.yaml` | Input settings used for this run |
| `bom.csv` | Selected components, material, finish, supply and source references |
| `changes.csv` | Selection and field differences against the 143-line master BOM |
| `design.json` | Resolved item data, CAD substitutions, local file hashes and inactive mount copies |
| `models/` | Generated plate STEP files for any thickness overrides |

The resolved BOM has 142 lines. The profile chooses one primary receiver
and one mount. `holybro-f9p` selects 2331 and `here4` selects 2333. The
backup receiver stays unchanged. Line 3250 uses the selected model and the
indicative historical quote from the master data. A local copy of the other
mount is retained and ignored. Remove any YAML overrides for inactive IDs.

## What you can edit

| Input | Effect |
| --- | --- |
| `stock.tube_wall_mm` | Changes the common bore of the three tube designs, their stock descriptions and CAD. The outside diameter and cut lengths stay fixed. |
| `stock.sleeve_length_mm` and `stock.sleeve_diameter_mm` | Rebuilds the four sleeves and keeps their outer ends aligned with the skids. |
| `plate_thickness_mm` | Rebuilds plates 1111, 1112 and 1113 individually from their mating faces. The lower face of 1111 and upper faces of 1112 and 1113 stay fixed. Other parts keep their poses. The separate 3324 heatsink drawing supports the same field and keeps its lower face fixed. |
| `beam_wall_mm` | Rebuilds the walls of 1211, 1212 and 1221. The input is a per-ID mapping like the plate thickness settings. |
| `materials` | Sets descriptive defaults for `3d-print`, `cut-to-length`, `laser-cut` or `harness`. A laser-cut default also affects copper busbars. Prefer individual overrides for dissimilar materials. |
| `parts` | Overrides a specific item's material or finish where applicable. Add notes, supplier details or a price. Quote the part ID. |

For example, the following profile records a finish proposal for one plate.
All omitted settings inherit the reference values.

```yaml
primary_gps: here4
parts:
  "1111":
    finish: "Anodized sample"
    notes: "Check fit and surface requirements before approval."
```

The optional `supplier` mapping takes `name` and either `part_number` or
`url`. A changed supplier, custom source, material or dimension clears the
old price. Provide `unit_cost_usd` only with a new quote. Lines included
in kits inherit their purchasing relationship. Stock 1310 and 1320 must
share a material. Material names select available densities for the optional mass estimate.
They do not change stiffness, colour or tolerances in CAD.

## Edit actual design files

Create another profile to keep experiments separate, then select sources
by their BOM IDs. The last command is optional and copies all remaining
editable sources without replacing local edits.

```sh
python -m quiver.variant create study --gps here4
python -m quiver.variant fork study 1111 2312 3330 HAR-0001
python -m quiver.variant fork study all
```

Open `profiles/study/local/<ID>/`. Preserve the source filenames, part
origins, axes and board project directories. Move a local folder outside
`local/` to revert that item to the shared source. Record the profile and
its local files together in version control.

- **Mechanical.** There are 25 editable mechanical lines and 26 STEP files.
  The two busbars share ID 4010. Six of these lines are purchased mechanical
  components whose models can be replaced for fit review. Their internal
  manufacturing designs are unavailable. A forked STEP takes precedence
  over its base file. Plate thickness changes use the forked profile as
  input and require a uniform section.
- **Electronics.** The four project copies include schematics, layouts and
  local libraries. Old fabrication exports are excluded. The KiCad review
  uses the selected project, including child sheets. Changed connectivity
  remains flagged against the upstream baseline. Editing KiCad cannot
  update the 3D assembly automatically. For 3310, 3320 or 3331, place a
  reviewed STEP of the same name as the [board model](../src/quiver/equipment/pcb/steps/vendor/)
  directly under `local/<ID>/`, alongside the KiCad project directory.
  The carrier 3330 is embedded in the main 3310 assembly STEP. Editing the
  carrier layout requires a separate check against that assembly.
- **Harness.** Each of the 28 lines gets an editable section from the
  [guide](../docs/Manufacturing/Harness-Manufacturing-Guide.mdx), including
  any shared range. Only the selected line refers to the new document.
  Changing text does not change board wiring or validate connections.
- **Purchased hardware.** The remaining 81 lines represent purchased
  modules, hardware, consumables and tools. You can track sources and
  quotes. A supplier change cannot change a module's geometry, pinout,
  driver or firmware. Vendor internals and the archived controller image
  stay outside the profile.

## Mount and enclosure bores

Use the following command to inspect groups on selected parts in a profile.
It reads the original or forked STEP before any profile changes.

```sh
python -m quiver.variant bores custom 2311 2312 2331 2341 2411
```

The Here4 profile uses 2333 in place of 2331. Each group is identified by
the axis, original diameter and length of a straight cylindrical section,
in millimetres. A group can include several locations, including blind
holes. Inspect the printed count before changing the entire group.

This example restates the original diameter of the four bores on 2341.

```yaml
bore_diameters_mm:
  "2341":
    "Z/3.2/6": 3.2
```

Run `python -m quiver.variant build custom --parts` to validate the input
and inspect the meshes. Profile changes apply to generated solids in
`models/`, with the input STEP and original placements preserved. Use
`--assembly` in the same command for the assembly export. These inputs
are separate from the frame editor.

The feature handles complete, axis-aligned cylinders on 2111, 2131,
2211, 2311, 2312, 2313, 2321, 2331, 2333, 2341, 2411 and the repaired 2412. It does not infer a fastener fit or update other
components. Counterbore stages are independent. Verify wall thickness,
clearances, and mating hardware separately. See the [print review](../src/printing/README.md)
for geometry checks and exclusions.

## Attachment spacers

The [spacers profile](spacers/profile.yaml) demonstrates depth changes on
both sides and the bottom. These are sample dimensions for fit review.
Run from the root with KiCad 9 installed for the last command.

```sh
python -m quiver.variant editor spacers
python -m quiver.variant build spacers --parts
python -m quiver.variant build spacers --board-fit
```

Open the editor HTML and use the [frame editor workflow](frame/README.md)
with the `profiles/spacers/` directory. The 2111 side sketch uses Y and Z
coordinates on X = −150 mm. Its outer contour, cable opening and four
circular holes generate both side spacers. The editor saves the depth
under `spacer_depth_mm`. The [2131 bottom sketch](spacers/sketches/2131.json)
uses the original flat end at Z = −155 mm. Its depth is measured from the
fixed frame face at Z = −125 mm. Keep the underlying section unchanged
where |X| ≤ 10 mm and Y ≥ 8 mm. This preserves the molded wiring passage.
The preview shows the flat end and shades the protected area.
Use `sketch NAME 2111 2131` for another profile.

Set `spacer_depth_mm` for quoted IDs `2111` and `2131` in YAML. Both
original depths are 30 mm. The bottom part 2131 keeps its molded wiring
notch and extends or trims the straight end. Depths at or below 9.3 mm
intersect the notch and are rejected. This is a geometric limit only.
Do not combine a spacer depth or spacer sketch with a local STEP or bore
override for the same part. Separate bore-only studies are supported.

The plate and its PCB follow the change in depth along the spacer normal.
`bottom_plate_shift_y_mm` translates the bottom plate and its PCB together
in Y. Independent board offsets are then relative to the plate. The
[spacer results](../verification/README.md#spacer-stack) cover numerical
alignment. Check the surrounding assembly and fasteners separately.

## Component records

The [compatibility catalog](../bom/compatibility.yaml) links both receiver
options to mounts and vendor models, the carrier to its controller and
firmware target, and each layout to its baseline model when available.
The `pairings` entry in `design.json` reports differing layout or STEP file
hashes. The reference hashes record file identity only. Any change, including
silkscreen or line endings, may trigger review. No physical dimensions
are inferred from a hash.

## Board fit and interference

The original assembly uses an older 3331 board. The opt-in
[interface-v14 profile](interface-v14/profile.yaml) selects the existing
V1.4 model and registers its four mounting holes to each 2112 plate.
The original assembly and upstream pose records remain unchanged.

```sh
python -m quiver.variant build interface-v14 --parts --boards --board-fit
python -m quiver.variant build devkit --board-fit
```

Use KiCad 9 on PATH or append `--cli build/kicad-toolchain/cli` in this
workspace. Both commands return 1. The V1.4 board aligns with its
plate, while the bottom plate-to-spacer mismatch remains. The component
courtyard and harness audits also remain open. Inspect `review.md`, `board-fit/substrates.csv`, `board-fit/mounts.csv` and
`board-fit/spacers.csv` in the printed directory. The four numbered STEP
files in `board-fit/` are bare substrates in KiCad coordinates.

To try the same placement in another profile, copy both
`attachment_board_model: v1.4` and the `attachment_offsets_mm` mapping.
The two values per side are global Y and Z translations in millimetres.
The bottom pair uses X and Y. Omitted offsets are zero. Board depth and
orientation stay fixed. Omit the model setting to keep the original STEP
or provide your own forked 3331 STEP. Selecting both a local model and
the V1.4 model is an error. Add `--assembly` to export the chosen placement.

The check returns 1 on a substrate difference, hole misalignment or solid
overlap. It also retains any failure from `--boards`. It expects a single,
flat substrate per layout, populated 3331 models and the PT3 four-hole
pattern. Ambiguous assets or missing inputs stop the run. See the
[measurement limits](../verification/README.md#board-fit) before interpreting results.

## Battery contact review

Use `python -m quiver.variant build battery-fit --battery-fit` to compare
the repaired 3410 pack with 2312, 2313 and the placed 3320 assembly.
The command returns 1 for the recorded overlaps and retains the review
directory. It uses the same board simplification as the full scan. A
failed or invalid intersection interrupts the run. The separate
`battery-fit/` directory contains a summary, one row per intersection
piece and STEP files in assembly coordinates. These are intersection
volumes for inspection, never replacement parts. The
[contact record](../verification/README.md#battery-contact-regions)
explains how to interpret the zero-based indices.

## Converter lead trial

```sh
python -m quiver.variant build devkit --mount-fit
python -m quiver.variant build lead-fit --mount-fit
```

The first command reports the reference 2311–3310 overlap and exits 1.
The second uses [the lead profile](lead-fit/profile.yaml). The optional
`converter_tail_mm` setting gives the modeled protrusion below the substrate
for the seven observed contacts near PS2 and U4. The example uses 0.5 mm
to test a geometric hypothesis. It supplies no installation dimension.
Only positive values below the shortest original protrusion (2.405 mm)
are accepted. The tool requires the reference 3310 board, STEP revision
and measured contact axes. Remove the setting to use original geometry.

The setting also applies to the placed board for assembly export, mass
and full interference checks. `--board-fit` compares the unchanged substrate.
The local `mount-fit/` report covers one pair only. Open `leads.csv` for
individual distances and `mount-and-ends.step` for the installed mount
and exposed lead fragments. There is no solder or vibration model.

## Assembly interference and partial mass

The [mechanical-review profile](mechanical-review/profile.yaml) combines
the V1.4 interface placement and the optional cap repair. It leaves the
reference profile untouched. Run from the repository root.

```sh
python -m quiver.variant build mechanical-review --parts --mass --interference
```

This command can take several minutes. It returns 1 for measured overlaps
or incomplete checks and still writes the report. An input or tool error
prevents publication. Omit `--interference` to calculate mass alone.
Add `--assembly` to export the same placed model as STEP. Add `--boards --board-fit` with KiCad 9 to include the electrical and interface checks.

- **Cap.** Set `repair_cap: true` to generate the [2412 candidate](../src/printing/README.md)
  under `models/` and use the same file for the mesh, interference check
  and assembly. It only accepts the original source revision. To use a
  forked 2412, omit this option. Without either change the reference
  assembly retains the original cap.
- **Interference.** Open `interference/review.html` offline. Search by BOM
  number or interface and filter overlaps and incomplete cases. Select an
  interface to see the region bounds. `regions.csv` records every positive
  intersection solid in pairs above the threshold, with zero-based indices.
  `pairs.csv` lists pairs
  that passed the bounding box filter. Suffixes such as `-1` identify
  successive instances of the same label in assembly order. The scan
  compares different instances at their current poses. It omits contacts
  within a purchased assembly, unmodeled items, moving clearances and
  manufacturing tolerances. An overlap is a review finding. Review
  whether it is an intentional fit, an import defect or a design issue.
- **Mass.** Inspect `mass/instances.csv`, `mass/materials.json` and
  `mass/summary.json`. The subtotal and coordinates only cover included
  bodies. The summary also lists BOM entries without a separate CAD
  instance, including items already embedded in other models. Avoid
  counting those twice.

The [materials catalog](../bom/materials.yaml) supplies initial bulk
densities for aluminum, copper and a comparable carbon tube. It leaves
unknown densities empty. A profile can provide a positive effective
density for a selected material in g/cm³, or a mass in grams **per
placed instance** of a quoted BOM ID. For example, the following input
overrides the aluminum density for a sensitivity study.

```yaml
density_g_cm3:
  Aluminum: 2.68
unit_mass_g: {}
```

A unit mass takes precedence over density. The model puts that mass at
the geometric centroid, an approximation for equipment with nonuniform
mass distribution. Mixed-solid components require a unit mass. Parts with
unknown data or invalid solids remain excluded. Printed parts need a
process-specific effective density or a mass estimate from the slicer.
The calculation uses the world-coordinate system of the CAD assembly
and assumes uniform gravity. It cannot establish the aircraft's balance
from a partial model.

## Additional engineering studies

The [fit-review profile](fit-review/profile.yaml) extends mechanical-review
with three imported solid repairs, a corrected GNSS stack and a numerical
adjustment to the adapter seating. The [mass study](mass-study/profile.yaml)
uses the same geometry plus eight indicative component masses from the
[Dev-Kit report](../docs/Engineering-Reports/Dev-Kit-Engineering-Report.md).
From the repository root with the Python environment activated, run

```sh
python -m quiver.variant build fit-review --parts --interference
python -m quiver.variant build mass-study --mass
python -m quiver.variant build interface-v14 --boards --board-fit
```

All three commands use fresh directories. The two reviews with open
findings return 1 and retain their output. Model repairs can take several
minutes. Use the same profile name and combine flags to review one design
in a single directory. Review the [engineering results](../verification/README.md)
before considering any downstream use.

| Profile field | Input and effect |
| --- | --- |
| `vendor_repairs` | List quoted IDs from `3210`, `3220` and `3410`. Rebuilds only the known source revisions and uses the resulting binary BREP files in the placed model. |
| `f9p_mount_shift_mm` | Finite vertical translation of the Holybro mount and receiver together. A nonzero value requires the F9P choice. |
| `seat_adapters` | Aligns each 1330 to the lower plate and derives tube, joint and sleeve positions from the same tilted axis. Requires reference 1113, 1330 and 1340 geometry. Rejects pose corrections above 0.0001 mm. |

The binary BREP files are native Open CASCADE shapes. Use
`quiver.common.read_binary(path)` with a `pathlib.Path` to open them.
A subsequent STEP export can change topology. The reference models and
their archived placements are unchanged. Static checks do not test
cables, screw preload, hinge motion, material compression or build tolerances.

### Plate analysis and drawings

`--parts` also creates nominal SVG sheets and `geometry/circles.csv`
from the exported DXFs. Coordinates use the original DXF origin. The
schedule includes stand-alone circles only. Refer to the DXF for arcs,
slots and other contours. The SVG approximates arcs for display and
carries no machining tolerances.

Install the optional analysis dependencies alongside the CAD package.
Use a new output directory for each study. Gmsh needs the platform's
OpenGL utility library. The default STEP is the reference lower plate.
To study a profile change, pass the generated plate STEP under `models/`
as `--step`.

```sh
python -m pip install -e './src[dev,fea]' -c src/constraints.txt
python -m quiver.plate_fea --output build/lower-plate-study
```

The example imposes a 0.01 mm extension in X on opposite straight
boundaries of a uniform plate. Both ends are free in Y except for one
node that prevents translation. The calculation uses plane stress with
illustrative isotropic inputs. Change `--young-mpa`, `--poisson`,
`--extension-mm` and `--sizes` as required. The two size limits are in
millimetres, coarse first. The solver checks area, boundary count,
reactions, strain energy and refinement. Each run records the input
digest, two Gmsh meshes, numerical arrays and a stress plot. The
two-dimensional fixture cannot predict bending, vibration, buckling
or flight loads.

### Package and compare

Use the directories printed by completed builds. The first run is the
comparison baseline. The example uses shell variables for two output
paths. Choose a new ZIP path outside the runs.

```sh
python -m quiver.review_package "$FIRST_RUN" "$SECOND_RUN" --output build/comparison.zip
```

Open the root README for cost coverage and report links. The package
contains BOM differences, profile snapshots, recorded checks, generated
files and SHA-256 checksums. Unpriced entries are listed separately.
Costs are indicative. The package is for review only. Check which
profiles, files and checks are included before sharing it.

## Export and verify

```sh
python -m quiver.variant build study --parts
python -m quiver.variant build study --boards --cli build/kicad-toolchain/cli
python -m quiver.variant build study --assembly
```

Combine the flags to keep outputs in one run. Omit `--cli` if KiCad 9 is
on PATH. Board errors, projected conflicts, harness flags or changes in pin membership return exit code 1
with reports under `boards/`. Input or tool errors prevent publication.
The mechanical review writes four DXFs and eleven selected meshes under
`geometry/`. The full assembly export can take several minutes and roughly
600 MB. STEP colours may be absent on compound parts.

Review [known design limitations](../verification/README.md) before relying
on any output. The mesh exporter retains the separate cap repair candidate.
The assembly uses the original cap unless a local replacement or the repair option is selected.
No profile establishes clearance, structural strength, compliance, electronic
compatibility or readiness for operation.

## Clearance profile

[clearance-study/profile.yaml](clearance-study/profile.yaml) extends the
F9P interface comparison. Copy the whole profile directory to retain the
2341 sketch and the supplier groups. Edit the copy and run
`python -m quiver.variant build NAME --parts --interference --jobs 4`.
See [results and limitations](../verification/CLEARANCE.md).

Use `reliefs_mm` for named subtraction tools on the reviewed original
2211, 2312, 2313, 2321, 2331, 2333, 2411 and 2412 models. Only the active
receiver mount is available. Six numbers give minimum and maximum XYZ
corners. Seven give the starting XYZ corner, three positive lengths and
rotation about the positive Y axis in degrees, in the source STEP frame.
Tools run in file order. Each must remove material, retain a single valid
body and preserve the complete cylindrical bore rims. The cap needs
`repair_cap: true`. Do not combine a relief with a local STEP or bore edits
on the same part. Face registration requires its original support geometry.

The separate `lower_head_envelope_mm` field takes diameter and height
for all five lower head envelopes in 2311. Their nominal shanks are
fixed. Neither the printable body nor FAST-014 changes. Assembly scans
exclude contacts within the same BOM instance. Review bearing area,
hardware substitutions, local thickness and sealing separately.

When overriding a supplier-group member in the mass editor, keep the
downloaded profile and its sketches in a separate folder without the
overlapping group file. Build that copy with `--mass`. The nine-case
`--distribution` comparison expects both original groups.

## Offline engineering desk and additive features

The [engineering desk](../verification/DESK.md) exports a profile ZIP
containing the selected configuration, the 2341 sketch and the supplier
sets. A download is an independent trial. The in-browser model stays on
the fixed clearance snapshot until a separate CAD rebuild.

Use `python -m quiver.variant build surface-example --parts` to reproduce
the standalone [feature examples](surface-example/profile.yaml). The
`surface_pads_mm` mapping accepts the eight relief-capable part IDs.
Each named entry contains an outward axis such as `+Z`, a center point
on a planar face in source coordinates, and a size list. Two dimensions
specify diameter and height. Three specify width, length and height. Width
runs along positive X, except on X faces where it runs along positive Y.
Length follows the cross product of the outward normal and width direction.
All dimensions are in mm.

The full footprint must fit inside the face, including a conservative
circumscribed circle for rectangular pads. Reliefs run first. A local
STEP or bore override on the same part is incompatible. The cap needs
`repair_cap: true`. Feature changes on registered supports require
`register_faces: false`. Use a Here4 profile for part 2333. Recheck
mating geometry, mass, tolerances and support loads after each edit.

## Contours, bore layouts and fit budgets

The [contour example](contour-example/profile.yaml) uses the same pad centers and local
axes. Replace `size` with `profile`, `operation` and `depth`. A profile contains
three to 128 distinct local XY points in millimetres. Closure is automatic.
Choose `boss` for an outward prism or `pocket` for an inward cut with a floor.
The entire polygon must lie inside one planar face. The conservative disk
test may reject corners near edges. The feature checks retain complete bore
rims. They cannot establish minimum wall thickness or joint performance.

The [bore layout](bore-layout/profile.yaml) lets a diameter entry take the
form `{diameter: 4, offset: [0.1, 0]}`. The two offsets move the entire
group on the transverse axes in alphabetical order, so an X bore uses
Y and Z. A numeric diameter retains the original axis. The exporter
fills each moved hole and cuts a new cylinder, checks volume and matches
rims one to one after reimport. Other parts and the embedded hardware on
2311 retain their original positions. Verify mating patterns separately.

Use the [margin study](margin-study/profile.yaml) to reproduce an independent
clearance comparison. The four enlarged pockets still leave three battery
conflicts. The [handover](../verification/HANDOVER.md) explains the results,
saved desk settings, local ZIP rebuild and tolerance forms.

## Individual holes and native channel trial

The [offline studies](../verification/OFFLINE.md) cover the blank-solid
workflow, the standalone hole editor, the full assembly recheck and
the local desktop runner. Use the separate
[native-passage profile](native-passage/profile.yaml) to edit the 2131
cable channel. Its four inputs use millimetres. Positive drop moves the
channel center below the mounting plane. The lip extends along positive
Y. The trial replaces the molded mouth with a straight open U-section.
The existing 2131 workflows retain the original shape.


For a fully sketched 2311 alternative, edit [adapter-recipe.json](adapter-recipe.json)
or the downloadable mount editor. Generate with
`python -m quiver.adapter_recipe profiles/adapter-recipe.json --output build/adapter`.
The deck, sixteen bosses, holes and rib are generated from the recipe.
The original complex root blends are approximated by circular profiles.
The reference body stays in the unchanged base assembly.
