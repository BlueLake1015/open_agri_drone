# Quiver PT3 engineering desk

22 December 2026 · F9P clearance profile · **HOLD for manufacture and operation**

Open the downloaded `index.html` in a current desktop browser. It works
offline. The assembly requires WebGL 2 and gzip decompression. No server,
login or installation is required to inspect the results. The project CAD
environment is required to recompute geometry. The 3D display, drawings and
mass cases always describe the recorded clearance profile.

## Using the desk

| View | What it does |
| --- | --- |
| Overview | Rotate the model and compare adverse shifts at seven interfaces. |
| Configure | Adjust stock, spacer, head, post and pad dimensions. Export an independent profile ZIP. The ten-part sketch editor is also available as a separate download. |
| Assembly | Select an overlap or isolate any of 81 instances. The viewer's own weight editor has a separate download. |
| Drawings | Browse 31 printable nominal sheets. Download SVGs and the corresponding circular feature schedules. |
| Mass study | Change fill, propeller share, set mass and pack mass across 108 precomputed cases. |
| Purchasing | Search all BOM fields, missing prices, supplier records and tier comparisons. Export filtered CSVs. |
| Records | Download revision-bound worksheets and browse the 22 assembly steps and wiring reviews. |
| Evidence | Inspect the disarmed simulator inventory, plate and circuit studies, CAD data and licenses. |
| Studies | Edit hole patterns, review rivet allowances and inspect the P74–P113 register. |
| Handover | Review all 48 follow-up items, the group selector tests and the independent clearance trial. |

Keep edits and evidence outside the original package. Use Save locally to store a named draft. Browser availability varies for local files.
Use Download settings for a portable copy. Unstored edits disappear on reload.
The [handover](HANDOVER.md) covers the new local regeneration command. Extract each exported profile into a **new**
`profiles/NAME` directory. Run `python -m quiver.variant build NAME --parts
--interference --jobs 4` from the checkout. The profile includes its beacon
sketch and group inputs. Keep the independent sketch workbench in a separate
directory. A completed build with findings returns exit status 1.

## Results and decisions

### P12–P15 · Procurement, interfaces and tolerances

The [supplier register](desk/suppliers.csv) links device identities to the
affected harnesses. The [S2L data sheet](https://wiki.slamtec.com/download/attachments/83066883/SLAMTEC_rplidar_datasheet_S2L_v2.0_en.pdf?api=v2#page=12)
documents a five-lead interface. The BOM names S2L while the Arrow Dev-Kit
report identifies S2M1-R2. The [MR82 product page](https://www.nanoradar.com/Products_UAV-Radar-MR82.html)
lists CAN and UART and describes a UART-only controller firmware case.
The harness specifies CAN. Obtain the actual device revision and protocol
record before approving either cable. The [discontinued Mateksys receiver](https://www.mateksys.com/?page_id=2853)
needs a sourcing decision. No substitutions were made.

The [attachment trace](desk/contacts.csv) matches each of ten independent
schematic nets to its two board features across three cables. Twelve J1
contacts share ten nets. This explains the different counts. The two
side cables still connect source pins marked unused to a switched rail.
A match by net name cannot verify physical termination. The [clearance
study](CLEARANCE.md) lists the separate gauge and wiring conflicts.

The [new gap measurements](desk/gaps.csv) distinguish nominal clearance
from freedom from volume overlap. The two arm-to-cover gaps measure
0.04519 mm, two guide-to-mount gaps measure 0.04700 mm and the cover
touches the enclosure. The two alternative screw envelopes have about
0.29714 mm radial clearance. Only those two retain a positive residual
when each side moves adversely by 0.05 or 0.10 mm. None do at 0.25 mm.
These are independent sensitivity cases. A negative residual means
clearance cannot be guaranteed under that bound. The original three
battery clashes remain. No supplier tolerances have been assigned.

The [price comparison](desk/pricing.csv) uses ten exact-code listings.
Nine samples sum to USD 162.95 at the recorded quantities. The tenth
break requires 100 leads while the BOM orders 50. The 91 blank order
lines comprise 36 fastener lines, 28 harnesses, 11 prints, ten consumables
or tools and six harness supplies. The desk identifies quote needs on
each line. The four Phoenix samples include earlier pricing evidence.
No sample replaces a quote. Do not add a component subtotal to an
assembled board price or count filament already covered by CONS-006 twice.

### P16–P19 · CAD, mass, structural, thermal and circuit checks

The additive feature tool accepts round and rectangular pads on eight
original printed designs. It checks the complete base against one planar
face and rejects edge crossings, intersections, invalid solids and changes
to the existing complete bores. It runs after any reliefs. The [independent
examples](desk/surface-pads.csv) cover the seven active F9P parts. No pad
was applied to the reference assembly. A successful individual export
cannot establish assembly clearance or strength.

The [unit table](desk/units.csv) contains geometric centers and tensors
for one gram in each placed shape. The 2311 row uses the printable solid
and excludes the embedded hardware. The [mass grid](desk/mass-grid.json)
reconstructs the previous nine cases first. It varies the earlier fill
and set distribution assumptions, the 748 ± 10 g propulsion set and
four pack values spanning the existing 11.4 kg entry and the
[listed Molex pack](https://gensace.de/products/tattu-4-0-30000mah-53-2v-35c-14s1p-lipo-battery-pack-with-molex-plug)
comparison. The subtotal spans **18.707–19.520 kg for 65 of 81 instances**.
These are extrema of the sampled combinations. They exclude 16 instances,
embedded hardware, unmodeled components and any agricultural installation.
The interval cannot establish available payload. The earlier component
assumptions are retained for comparability, including the 4 g beacon entry
whose [supplier listing](https://dronescout.co/dronebeacon-mavlink-remote-id-transponder/)
gives a different figure. Obtain installed masses and centers.

[Upper](desk/1111.json), [middle](desk/1112.json) and [lower](desk/1113.json)
plate studies use three meshes of each perforated STEP face. A linear
Kirchhoff plate model with Morley triangles applies one uniformly
distributed newton across the plate and clamps both X extremes. It uses
the earlier illustrative modulus of 69 GPa and Poisson ratio of 0.33.
Force and work balance are checked. The last two meshes differ by less
than 0.24% in mean compliance. A separate transient diffusion model sets
the right edge to one and the left to zero, with the other boundaries
insulated. Backward Euler runs of 16 and 32 steps sample dimensionless
time up to 0.25 in units of width squared over diffusivity. These exercises
do not establish assembly response, service temperatures or fatigue life.

The [AC study](desk/ac.csv) groups 19 candidate capacitors using the
battery and controller-carrier schematic nets. It includes tolerance
endpoints, nominal values, 50% or 100% illustrative retention and single
open components. The 126 remaining fixture networks each have five
frequency samples from 1 kHz to 10 MHz. Fourteen separate open cases
leave no modeled branch. A 20 mΩ series resistance and 1 nH inductance
per capacitor and a 1 GΩ DC reference are assumptions. The 630 ngspice
magnitudes match the independent complex calculation within 1e-7 relative.
Actual bias curves, board parasitics, return paths, source impedance and
active loads remain unknown.

### P20–P23 · Firmware, drawings and service records

The [firmware inventory](desk/sitl.json) contains four independent,
disarmed simulator starts. The 66 selected values read back as expected.
Both default starts returned 269 of 280 names, including the run that
unhides groups. The 11 unanswered requests cover five CAN parameters,
four avoidance fields and two receive IDs. No conclusion about target
availability follows from a missing response. The [16 comparisons](desk/configurations.csv)
check storage types for all eight combinations of archive fragments against
both inventories. The [follow-up inventory](HANDOVER.md) retrieves all 280 names with selected groups. The [isolated trials](OFFLINE.md) subsequently loaded all eight combinations. Neither the type
screen nor the standby readbacks resolve the four firmware decisions in
the [clearance study](CLEARANCE.md).

The drawing folder contains 11 printed-part sheets with orthogonal mesh
projections and a mid-height section, four nominal flat drawings, 12
separate beam views and four stock sheets. Mesh projections include hidden
edges and omit smooth triangulation edges. The [112 cylindrical bores](desk/bores.csv)
use local CAD axes. They exclude partial or interrupted bores. The
[65 beam circles](desk/beam-circles.csv) are face features, so one drilled
axis can appear twice. The stock schedule excludes kerf and rejects.
All acceptance tolerances remain pending. The [assembly register](desk/assembly-steps.csv)
tracks the original guide's 22 steps and explicit fastener declarations.
Step 12 includes both alternative GNSS mounts. Use the selected BOM for
applicability. Installation and inspection records are blank.

Use the supplied `reference` folder for RUN below, or the matching
mechanical build directory. Use a copy of the `records` folder for FORMS.
A new CAD export may change the configuration digest. Preserve the
original revision with each returned log.

```sh
python -m quiver.desk_records "$RUN" --returned "$FORMS" --output build/returned
python -m quiver.inspection_review "$RUN/geometry" --returned "$FORMS/measurements.csv" --output build/dimensional
python -m quiver.desk_mass verification/desk/units.csv --overrides "$FORMS/missing-mass.csv" --output build/updated-mass.json
```

- **Traceability.** Append events in date order. Use ISO dates, a unique
  serial or internal tag, BOM ID, reviewer and evidence. Record the lot on
  receipt. Valid actions are `receive`, `inspect`, `install`, `service`,
  `remove`, `quarantine` and `retire`. Installation requires inspection and
  an unoccupied matching CAD slot. Repeat the slot for service while installed
  and removal. Reinspect removed items before reinstallation. A quarantined
  item may only be retired in this review log. An absent service interval
  stays unknown. Only modeled instances have installation slots. Maintain
  separate build records for unmodeled subassemblies and bulk supplies.
- **Quotes.** Preserve all 140 order lines and immutable item columns.
  Duplicate a line to compare multiple offers. Enter the exact part, vendor,
  USD unit price, minimum quantity, pack multiple, additional USD cost,
  issue and expiry dates, evidence ID and reviewer. The comparison rounds
  demand up to a whole pack. Expired, incomplete, unnumbered and alternative
  parts stay out of automatic totals. Use `--as-of YYYY-MM-DD` to reproduce
  the assessment date.
- **Inspection and mass.** Use the [measurement instructions](CLEARANCE.md)
  for finish-specific limits and uncertainty. Supply a positive mass and
  evidence source for each omitted instance being assessed. Leave other
  rows blank. Uniform mass distribution within each geometry is assumed.
- **Application review.** Preserve each question. Leave unresolved rows blank
  or record `submitted`, `blocked` or `not applicable` with evidence, reviewer,
  date and an expiry where relevant. These are review records only. The
  tool never changes the release status.

### P24 · License and dependency review

The [design inventory](desk/assets.csv) fingerprints 165 files, including
58 CAD sources, 90 library or recovered files, nine firmware archive files,
six manufacturing archives and two license texts. The repository names
[CERN-OHL-S-2.0](https://spdx.org/licenses/CERN-OHL-S-2.0) for the hardware
project. Preserve source, notices and modification records. The labs and
[ArduPilot](https://ardupilot.org/dev/docs/license-gplv3.html) have their
own GPL materials. Review corresponding source, generator exceptions and
third-party distribution terms before a release.

The [firmware source register](desk/firmware-sources.csv) verifies the
reported ArduPilot revision and 21 locked submodule checkouts. Four
nested dependencies rely on sampled file headers. That evidence is
file-specific. The [Python inventory](desk/packages.csv) covers 93 CAD
and development pins including a platform-only wheel, two FEA add-ons and
ten Waf requirements. Entries can repeat between environments. The
`ocpsvg` distribution contains an Apache 2.0 license. The updated [follow-up audit](OFFLINE.md) found the Apache 2.0 notice
in the installed `cadquery_ocp` directory. Verify the bundled native libraries
separately. The proxy has metadata-only evidence. [Gmsh](https://gmsh.info/)
has separate GPL and linking terms. This inventory does not grant rights
for vendor STEP models, recovered libraries or toolchain redistribution.
The application ZIP does not bundle the installed Python environments,
KiCad, ngspice or Arm compilers.

### P25 · Agricultural compatibility and jurisdiction

The [15 questions](desk/application.csv) extend the [validation plan](VALIDATION.md).
The jurisdiction, operator, equipment model, product and site have not been
specified. No installation or field evidence has been assumed. The US and
EU examples are alternatives for scoping local review.

For a US proposal, check the exact activity against the [FAA Part 137
guidance](https://www.faa.gov/uas/advanced_operations/dispensing_chemicals)
and the applicable [EPA product labeling](https://www.epa.gov/pesticide-labels/introduction-pesticide-labels).
For an EU proposal, [EASA's open category](https://www.easa.europa.eu/en/faq/116450)
excludes dropping material. Review [Article 9 of Directive 2009/128/EC](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=celex%3A02009L0128-20190726)
and national implementation with the competent authority. The [FAO
review](https://www.fao.org/pesticide-registration-toolkit/registration-tools/risk-mitigation/inventory-of-risk-mitigation-measures/mitigation-measures/do-not-authorize-aerial-applications/en/)
covers restrictions and non-target exposure. None of these references
establishes authorization for a particular operation.

## Reproduce the offline deliverables

Use the project Python environment. For a fresh mechanical and board run,
follow [the clearance commands](CLEARANCE.md). RUN denotes the completed
mechanical directory and BOARDS the directory containing the four KiCad
XML netlists and audit CSVs. Use fresh output locations.

```sh
python -m quiver.variant build surface-example --parts
python -m quiver.desk_drawings "$RUN" --output build/desk-sheets
python -m quiver.desk_geometry "$RUN" --output build/desk-geometry
python -m quiver.desk_mass build/desk-geometry/units.csv --output build/desk-mass.json
python -m quiver.desk_electronics "$BOARDS" --output build/desk-ac
python -m quiver.sitl_review --expanded --catalog --python build/sitl-env/bin/python --output build/desk-sim
python -m quiver.desk_interfaces "$BOARDS" build/desk-sim/sitl.json --output build/desk-interfaces
for id in 1111 1112 1113; do
  python -m quiver.desk_fea "$id" --output "build/plate-$id.json"
done
python -m quiver.desk_provenance --waf-site "$WAF_SITE" --fea-site "$FEA_SITE" --wheel "$APPNOPE_WHEEL" --output build/desk-licenses
python -m quiver.desk "$RUN" build/desk-sheets --output build/engineering-desk --zip build/engineering-desk.zip
```

The plate studies need the optional FEA environment. The AC study needs
ngspice. The simulator needs the verified source and Waf build environment.
For the dependency inventory point WAF_SITE and FEA_SITE at their Python
package directories. The platform-only appnope wheel can be obtained with
`python -m pip download --only-binary=:all: --no-deps appnope==0.1.4`.
Compare new results with the archived evidence before updating records.
The desk builder packages the reviewed evidence and checks compatible
inputs. It never schedules work, deploys firmware or authorizes release.
