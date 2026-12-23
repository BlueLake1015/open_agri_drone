# PT3 follow-up studies

**HOLD for manufacture and operation.** Open **Studies** in the engineering
desk to inspect the [P74–P113 register](offline/queue.csv). P11 is excluded.
The original Quiver PT3 boards, purchasing list and firmware archive remain
unchanged. Three battery conflicts persist. There is no verified installed
agricultural equipment, usable payload estimate or field evidence.

## What changed in CAD

The nine CAD bodies in the stock package are 2211, 2311, 2312, 2313, 2321,
2331, 2333, 2411 and 2412. The two GNSS mounts are alternatives. The blank
solids preserve the noncylindrical surfaces from the source models. Each
JSON file defines individual cylinders by local start point, axis, diameter and depth. The four inclined
2411 bores include an explicit unit vector. The editor displays their
projected centerlines and diameter symbols. The [nine round trips](offline/stock.json) restore 110
complete cylindrical features. The largest absolute volume difference
was below 0.0025 mm³ using adaptive integration. This is numerical agreement
for the recorded shapes. It says nothing about manufacturing precision.

Open `hole-editor.html`, choose a part and axis and select a circle. Use
the list to select overlapping stages. Apply the edit before saving. Keep
the original archive intact. Save the JSON into a separate copy of the
matching stock directory with the original part number as its filename.
Run from the project checkout with the CAD environment active.

```sh
python -m quiver.feature_stock stock --parts 2331 --output build/edited-2331
python -m quiver.feature_stock build/new-blanks --extract --output build/reconstructed
```

The first command needs the blank and its JSON. It does not import the
original STEP model. The second extracts new blanks from the source CAD.
The rebuild verifies the blank hash, solid validity, volume and full circular
rims including split arcs. The resulting BREP is an individual body. Recheck
clearances, related bore stages, mating features and hardware separately.
2311 excludes the embedded hardware. The original molded surfaces still
lack native feature histories.

The separate `native-passage` profile builds 2131 from the end sketch and
a straight U-channel. The drop is the channel center depth below the
Z = −125 mm plane. The lip extends along positive Y. This trial omits the
original blended mouth, fillets and small lip details. The alternative
has a volume of 60,705.12 mm³. Its assembly scan completed 3,240 pairs with
no incomplete checks. It preserved [all three overlap volumes](offline/collisions.json)
at report precision. This is a geometry experiment. Cable fit and wear
remain open.

Add `--step` to generate checked STEP files alongside the BREP models.
The [exchange record](offline/exchange.json) covers all nine models.
The largest relative volume change on reimport was 0.0076%. The shareable
STEP models retain the single-body scope of each study. Inspect the
original surfaces and all interface constraints independently.

To check the hole editor output in the clearance assembly, use the ZIP's
`reference` directory and a copy of `stock`. Run from the checkout.

```sh
python -m quiver.stock_assembly "$RUN" stock --output build/stock-review --jobs 8
```

The runner uses all eight active F9P bodies, reapplies the five clearance
reliefs and preserves the 33 embedded hardware solids in 2311, including
the reference trial's head proxies. It checks seating planes and all
instance pairs. Supply `--parts 2331` for a single edited part. A completed
scan with overlaps returns 1 and leaves a comparison report. The [stock assembly](offline/stock-assembly.json) retained the three
original battery overlaps and all [23 regions](offline/stock-regions.csv).
The [seating checks](offline/stock-seating.csv) also passed. The output
covers the installed assembly. Internal clearance to embedded hardware
within a single instance still needs a separate check.

## Separate 2311 mount recipe

Open `adapter.html` in the ZIP or save the mount editor from Studies.
Select a post, change its position, outside radius, height or bore and
save the recipe. Deck thickness, root radius and center rib dimensions
are editable. The JSON also contains the outline and six cutouts as line
and arc segments. The editor previews the untrimmed posts on a 10 mm
grid. The CAD model trims them at the actual deck boundary.

```sh
python -m quiver.adapter_recipe adapter-recipe.json --output build/adapter
python -m quiver.stock_assembly "$RUN" build/adapter/stock --parts 2311 --output build/adapter-check
```

This separate trial generates the entire printed body from the sketch
and numeric parameters without an input STEP or BREP. Mounting hardware
stays fixed. The circular root profiles approximate the original spline
blends. The [reference recipe](offline/adapter.json) increases body volume
by 0.453 mm³ and area by 0.756 mm². The deviation is a net difference
and does not bound local shape errors. The 40° surface seam position
preserves the revolved profile while avoiding a STEP translation failure
observed at the zero-degree seam. The [separate assembly trial](offline/adapter-assembly.json)
checked all 3,240 pairs with no new overlaps. The same three battery
conflicts remained. Recheck the solid after any edit.

## Regenerating a desk export

For offline editing, download the profile ZIP and use the commands in
[the handover](HANDOVER.md). A previous desktop version could substitute
the simulator inventory for the mass-group text in exported profiles.
Regenerate those exports from this desktop. The importer continues to
check both immutable input files against the reference profile.

For direct regeneration, start the optional local CAD service from the
checkout with a trusted copy of this version of the desktop.

```sh
python -m quiver.local_desk path/to/index.html --jobs 4
```

Open the loopback address printed by the tool. **Configure → Build parts**
regenerates the CAD and inspection exports. **Rebuild assembly** also
runs the interference review and creates a separate viewer and comparison.
Download the resulting run ZIP. The primary desktop retains its original
snapshot. The service accepts a single job at a time, checks the local
origin and a session token, and provides only the most recent job for
download. Builds stay under `build/variants`. Ctrl+C stops the runner
after active work completes. Standalone HTML files use the ZIP workflow.

## Assembly and drawing changes

The [46 beam openings](offline/axes.csv) all have a unique plate center
within 0.00005 mm of the transformed CAD center. The study considers
nominal 4.2 mm openings only. For two equal circular openings and a
floating normal pin, the maximum center separation for nonnegative
clearance is the reduced hole diameter minus pin diameter. The calculation
subtracts the nominal offset, both radial axis errors and the chord
displacement from relative yaw about the frame origin. All movements
are taken adversely.

The [48 sensitivity cases](offline/budgets.csv) give positive margins at
all 46 locations in 26 cases, at some in seven cases and at none in 15.
Inputs are illustrative. This check treats each pin independently and
does not establish simultaneous assembly, head clearance, clamp force,
deformation or process capability.

The [drawing comparison](offline/drawing-changes.csv) records both export
hashes, coordinates and nominal dimensions for all 203 inspection rows.
36 rows retained their exact export. The other 167 reference regenerated
files. No tabulated nominal or location changed. A changed part can retain
all scheduled dimensions, as the new 2131 illustrates. Keep the two
revisions separate and review changed surfaces before reusing evidence.

## Mechanics, fatigue and mass

The [coupled plate study](offline/coupled.csv) uses the original three
perforated STEP faces, 13 paired rivet axes on the upper interface and
ten on the lower. It uses the X-extreme clamps and illustrative 69 GPa
modulus and 0.33 Poisson ratio of the original fixture. Each shared
4.2 mm ring has a perimeter-weighted coordinate. Unit distributed and
ring loads generate static response shapes. These are the basis for
a reduced system with separate bending and conduction solves. Interface
spring or conductance scales range from zero to ten times the inverse
sum of the opposing local compliances.

There are 72 cases over three mesh settings. The largest relative changes
in mean response between the final two meshes were 0.51% for bending and
0.31% for conduction, rounded up. Mechanical results use translational
plate mass only and a harmonic trial at half the first reduced natural
frequency. Thermal conductivity and volumetric heat capacity are normalized.
Thermal time and response have no assigned service units. The fixture
excludes actual preload, damping, attached mass, nonlinear joints and
service loads. It cannot predict whole-aircraft frequencies or temperatures.

The `boards.csv` worksheet accepts one gross populated board total per
3310 or 3320 CAD slot. Enter documented totals for its child IDs in grams,
including both switches together for 3313. Leave other child columns
blank. A documented absent child can have zero mass. A gross total is
counted once. Its remainder is shown separately. Use the complete
board geometry for the estimated distribution. Each `segments.csv`
record represents one straight wire segment with a unique ID within the
harness, installed coordinates in mm and measured linear density in g/m.
The local tensor is that of a slender straight segment. Do not repeat
wires already in other masses. Thirteen harnesses have no cut table and
two kit entries are below the longest recorded cut.

A stress history requires strictly increasing sample times, one source
and one condition. The three-point rainflow count retains open residual
half cycles. Supply a matching S-N curve in `curve.csv` for the same
stress-range convention. No measured fatigue data were available.
Leave unused worksheets with their original headers only.

## Power and firmware

The [DC fixture](offline/rails.cir) checks the schematic paths of main
PS1 through F3 and PS2 through F4. The [REC20K data sheet](https://recom-power.com/pdf/Econoline/REC20K-Z.pdf)
and [REC30K data sheet](https://recom-power.com/pdf/Econoline/REC30K%28-Z%29.pdf)
provide nominal full-load efficiencies and regulation figures. The
behavioral sources use a linear droop hypothesis over 10–100% load and
extrapolate full-load efficiency across the sweep. The model assumes
48 V input, three series path resistances and thermal resistances of 10
and 15 K/W to ambient and 20 K/W between cases. The 108 [rail outputs](offline/rails.csv)
match an independent DC calculation within 1e-7 relative tolerance.
This checks the equations. Switching, isolation transients, protection,
PCB parasitics, actual load profiles and thermal performance remain
unverified. These models are local analytical approximations.

The [host build comparison](offline/replay.json) identified two absolute
paths in the ELF for the simulator test resources and AIS dataset.
With equal-length checkouts, only the paths and the GNU build ID differed.
Setting `AP_BUILD_ROOT=.` retained real source revision metadata and gave
byte-identical host executables in two different directory trees. This
changes relative lookup of external simulator resources. The disarmed
quad trials did not need those datasets. The target firmware was unchanged.

Eight independent starts loaded all archive combinations as simulator
defaults. The [results](offline/trials.json) include 2,128 matching
readbacks, including all 280 settings together. Two more isolated runs
returned identical records. No arm or parameter write commands were sent.
An isolated Linux network namespace had only loopback, including the
simulator multicast route. No external devices were attached. These tests
cover storage and standby. They cannot resolve the four firmware decisions
or establish embedded, radio or flight behavior.

## Supplier and application records

The [supplier register](offline/sources.csv) provides source links and
unresolved questions. [McMaster's FAST-021 listing](https://www.mcmaster.com/product/94459A140/)
confirms the nominal 5.7 mm installed length. The [geometric comparison](offline/insert-screen.csv)
flags 11 of 64 candidate straight segments shorter than the corresponding
listed insert. The [follow-up seat analysis](offline/seats.csv) separates six apparent
clearance holes. Four in the cover line up with the mount, and two in the
enclosure line up with the cover. Their mating endpoints match within
0.001 mm in the models. The four inclined 2411 bores complete the sixteen
candidate positions in the Step 20 enclosure picture.

Five remaining 4 mm candidate bores have a short straight portion and
material at the center 0.05 mm beyond the inner end. Three on 2312 are
5.0 mm long. Two on 2321 are 4.9935 mm long. The 2412 lid shows eight
4 mm candidates against twelve requested in Step 20. The four additional
vertical holes on the cap have 3.3 mm and 7.5 mm stages. Confirm which
revision the picture represents. The [counts](offline/seat-counts.csv)
are hypotheses. The stock editor orders cylinders by start coordinates.
Use part, position and axis to match earlier drawing rows, since the
ordinal within a bore group can differ. The
[S2L sheet](https://wiki.slamtec.com/download/attachments/83066883/SLAMTEC_rplidar_datasheet_S2L_v2.0_en.pdf?api=v2)
identifies S2M1-R2L. Obtain the actual device revision before resolving
the S2M1-R2 discrepancy. Pricing, alternative qualifications, R8 and
harness conflicts remain open.

The installed OCP license file matches the [upstream 7.8.1.1 notice](https://github.com/CadQuery/OCP/blob/7.8.1.1/LICENSE).
[624 installed shared objects](offline/libraries.csv) matched their
distribution RECORD digests. File identity does not establish redistribution
rights. Check bundled licenses and vendor model permissions separately.

Use the complete Records ZIP. Preserve the revision files. The scope
worksheet ties site, equipment and review evidence to the 15 application
questions and 13 hazard reviews. Enter a value or reason, disposition,
reviewer, source and date for each submitted item. The application and
hazard forms remain independent. Missing and expired entries remain visible.
No jurisdiction or approval has been inferred.

```sh
python -m quiver.offline
python -m quiver.offline --returned "$FORMS" --output build/scope.json
python -m quiver.load_records "$FORMS" --output build/load-records
```

## Reproduction

Use the original clearance run as RUN and a new `native-passage` run as
TRIAL. The latter returns 1 for the recorded contacts. BOARDS contains the
KiCad XML exports. The [handover](HANDOVER.md) and [desk guide](DESK.md)
describe the optional tools. Use fresh output paths. The simulator script
requires a verified pinned source, the Waf Python environment, Linux
network namespace support and iproute2.

```sh
python -m quiver.variant build native-passage --interference --viewer --parts --jobs 8
python -m quiver.assembly_checks "$RUN" "$TRIAL" --output build/constraints
python -m quiver.joint_fea "$RUN/geometry/circles.csv" --output build/joint-study
python -m quiver.active_rails "$BOARDS/main_pcb.xml" --ngspice "$NGSPICE" --output build/converters
verification/archive-sim.sh build/host-replay "$WAF_PYTHON"
python -m quiver.offline --libraries build/shared-objects.csv
python -m quiver.desk "$RUN" "$DRAWINGS" --stock build/new-blanks --output build/studies --zip build/studies.zip
```

The archive is an engineering review. Rebuilding the models requires the
matching source checkout. The [validation plan](VALIDATION.md) still applies.

## Upstream comparison

The workspace remains based on Arrow's `0369b57`. A separate
[comparison through 5d94e3d](https://github.com/Arrow-air/project-quiver/compare/0369b57...5d94e3d)
shows no changes under `src/`. Two later records are relevant.

* Arrow added an [EU sourcing option for latch 2430](https://github.com/Arrow-air/project-quiver/commit/f8b39876154f06550ef18a6dadd40a00515230e2).
  The [Protex catalogue](https://protex.com/media/catalog/Protex%20Product%20Brochure.pdf#page=8)
  identifies the stainless latch and the separate catchplate. Two sets
  at Arrow's historical figure would total about EUR 15.06. Keep this
  separate from the active USD order subtotal. Check the mating stack,
  quote and supplied items before accepting a substitution.
* Arrow's [December study](https://github.com/Arrow-air/project-quiver/blob/5d94e3dbd46ea7b89db17f98e9be197aa556e847/docs/Operations/T-03_Endurance-Metrics-Study/Report_of_T-03_Endurance_Metrics_Study.md)
  reports 20.94 kg for log 103 with the 30 Ah pack. That is 0.11 kg below
  the earlier engineering report's 21.05 kg reference. Neither figure
  identifies the sixteen remaining CAD masses or applies to a new build.


## Automated desktop regression

The optional Linux browser test expects a generated desk with its stock
folder. It checks the browser export through the Python importer, opens
all nine sets of bore controls, checks all 48 fit comparisons, and saves
one edited example outside the package. Run from the checkout using a
new output folder and the project Python environment.

```sh
npm install --prefix build/browser-test playwright@1.55.0 @sparticuz/chromium@140.0.0
node verification/desk-check.mjs build/studies build/desktop-test build/browser-test
```

## CAD-only bundle

The separate CAD review ZIP includes the nine reconstructed print bodies
in STEP and BREP, their editable blanks, the hole editor and the independent
adapter design. Its `parts/2311` files represent the recovered reference
body. The `adapter/2311` files represent the new sketch-based alternative.
Keep their input folders separate.

```sh
python -m quiver.feature_stock build/new-blanks --step --output build/rebuilt
python -m quiver.parts_package build/new-blanks build/rebuilt build/adapter --output build/prints.zip
```

The packaging command reimports each body, verifies cylindrical faces,
matches the pattern digests, checks volume and writes the file inventory.
Use the unchanged baseline and the unedited adapter recipe to reproduce
this particular archive.

## Hosted verification

The [GitHub CAD job](https://github.com/BlueLake1015/open_agri_drone/actions/runs/51247361243)
passed for commit `42f896f` on `pt3/workspace`. The [run record](offline/ci.json)
identifies the commit, steps and timestamps. It includes the tests,
profile validation, contour changes and assembly export. This run covers
the previously pushed handover. The P74–P113 changes were tested locally.
