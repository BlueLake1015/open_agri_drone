# Quiver PT3 design handover

**HOLD for manufacture and operation.** The current F9P comparison still
has three battery conflicts. The largest unresolved questions are the
installed battery and connector revisions, board and harness decisions,
physical tolerances and the intended agricultural equipment. The source
boards, approved-parts status, parameter archive and original parts list
remain unchanged. No prototype or field test was performed.

Open the package's `index.html` and choose **Handover**. The [48-item
register](handover/priorities.csv) maps P26–P73 to evidence and remaining
decisions. Use **Records** to download the whole set of forms. The
[engineering desk](DESK.md) describes the original comparison and the
[validation plan](VALIDATION.md) lists the evidence needed from a build.
The current assembly viewer and all measurements in the main tabs refer
to the original clearance study. A trial never replaces that baseline.

## A · Battery, electronics and supplier decisions

The [native checks](handover/native.csv) establish that the three battery
intersections cannot be attributed solely to a small rigid translation.
For each of 23 STEP regions, the program samples an interior point,
rechecks containment in both native solids and measures the minimum
distance to their faces. It reserves 0.01 mm for numerical noise and
caps the result by the STEP estimate. Both solids therefore contain a
ball of the recorded radius at the same point in this CAD model. Under
a relative translation shorter than twice that radius the balls still
intersect. The strongest bounds found per pair, rounded down, are
1.290 mm for mount 2312, 1.377 mm for cover 2313 and 2.593 mm for board
3320. The calculation does not determine a sufficient correction, a
rotation, or the real connector engagement. Supplier geometry could
change the result. Do not remove modeled connector material to hide it.

The [independent margin trial](handover/comparison.json) expands each
guide and arm relief by 0.20 mm on each of its six faces. All 3,240
instance pairs were checked again. The same three pairs still overlap
in 23 regions. The mount overlap decreases by 0.3365 mm³. Neither other
overlap changes at report precision. Both arm gaps increase from 0.04519
to 0.08008 mm and the guide gaps stay at 0.04700 mm. The trial removes
more material and fails to establish a 0.10 mm gap at any of the four
interfaces. Keep the candidate separate pending process and structural
review.

The [battery listing](https://genstattu.com/tattu-4-0-30000mah-53-2v-14s1p-35c-lipo-smart-battery-pack-with-molex-plug/)
associates TA430K14S35MHV with 46562-2657. It cannot identify the installed
pack. Obtain a dimensioned mating drawing and resolve the two guide
identifiers in the [clearance review](CLEARANCE.md). The drill worksheet
compares both J9 and J10 under two finish assumptions and two drill
references. Differences are diametral arithmetic. Process tooling, plating
and finish require fabricator confirmation.

The main-board form separates the seven library warnings and seven trial
moves across 12 distinct references. R8 remains a designer decision.
The 28 cable rows combine the pin, terminal and stock checks. The two
Phoenix connectors on each side lead share the same end. Including the
Molex peer leaves no common direct gauge for HAR-0012 or HAR-0013. The
bottom interface needs separate splice review. No cable or substitution
is approved. Check the S2L versus S2M1-R2 identity, radar protocol and
discontinued receiver before committing hardware.

## B · Custom CAD, drawing and inspection revisions

Save a named configuration in the browser or download settings as JSON.
Browser storage is local to the browser and may be restricted for files.
Import validates the configuration revision and field limits. Export the
profile ZIP to use the project environment. Run from the checkout.

```sh
python -m quiver.desk_build pt3-profile.zip --full --jobs 4
python -m quiver.variant build contour-example --parts
python -m quiver.variant build bore-layout --parts
python -m quiver.variant build margin-study --parts --interference --viewer --joints --jobs 8
```

The first command validates the ZIP and creates a fresh timestamped run
in `build/variants/desk-<digest>`. Omitting `--full` builds individual
parts only. Full builds include `assembly.html` and `comparison.json`
with settings and pairwise changes. A completed scan with findings exits
with status 1. Inspect the report before treating that status as expected.

The contour example produces five independent bosses and two pockets.
The bore example moves three groups in 2311, 2312 and 2331. Mating
hardware stays in place. These are editable operations on imported bodies.
The ten native sketches remain available. Complex molded features still
depend on the source geometry.

The additional 24 dimension sheets list 112 diameters, their 112 depths
and 65 beam-face circles. Beam views can repeat an axis. The first rim
uses local CAD coordinates and each beam circle uses its own face drawing.
The original 31 sheets and 323 inspection rows remain separate. Only
documented limits belong in the 289 new design rows. A returned form can
regenerate the dimension sheets with limits. A blank stays pending.

## C · Mechanics and mass

The [three-coordinate model](handover/stack.csv) reduces each clamped
plate to the inverse mean compliance of the finest mesh. Plate mass
and half of each intervening beam or wall mass are assigned to adjacent
coordinates. Three stiffness multipliers, four ratios at each of two
joints and three separate unit loads give 144 cases. Coupling stiffness
is the selected ratio times the smaller adjacent reference stiffness.
The checks cover reactions, reciprocity, positive modes and a separate
normalized heat balance. Ground heat conductances are unity, capacities
are mass fractions and coupling uses the same sample ratios. There are
no physical temperature, service load or aircraft mode predictions.
The fatigue calculator still needs a matched material curve and spectrum.
Use the blank curve and spectrum forms with the same condition identifier
and consistent stress ranges. Record a source for every row. The tool
rejects extrapolation. Run `python -m quiver.fatigue curve.csv spectrum.csv
--output cycles.json` for a linear damage study after the material and
cycle evidence exists.

The mass ledger maps all 142 BOM entries and a separate 2311 internal
hardware row. Six board-related entries need reconciliation before
counting. The [HM30 manual](https://res.siyi.biz/oss/other/2026/11/17/HM30_User_Manual_v1_8_f2c6af06.pdf#page=25)
excludes antennas from the air-unit weight. Both antenna masses remain
unknown. The [216 density cases](handover/density-trials.csv) apply
hypothetical uniform 1.0 or 2.7 g/cm³ densities to the 16 missing CAD
instances across all 108 existing scenarios. This demonstrates sensitivity
only. Neither density is a material assignment or bounding assumption.
Only 65 instances have prior mass inputs. No payload follows from these totals.

Use `missing-mass.csv` with the original desk tool for documented CAD
masses. Use `supplement.csv` for distinct, unplaced hardware or harness
totals and their own centroidal inertia in g·mm². Enter signed tensor
elements in assembly axes, centroid in mm, mass in g and disposition
`separate`. Attach evidence and reviewer. Review cross-item duplication,
especially between kit hardware and individual fasteners. The synthetic
grid with supplements remains a conditional calculation.

## D · Circuit and firmware studies

The four netlists contain [324 references](handover/models.csv). The
passive model includes 74 resistors, 38 capacitors, 13 fuse proxies,
five closed links and five open jumpers. It excludes 189 references.
Connector-only attachment circuitry has no modeled passive port.
Each differential capacitor port on the other three boards is tested
at 1 and 100 kHz in nominal, single-open and 10 mΩ short-proxy cases.
Links and fuses use a fixed 10 mΩ proxy. Each capacitor includes the
earlier 20 mΩ and 1 nH assumptions. KCL and real power balance are
checked for 170 connected cases. The other 34 have no modeled path.
See the [port results](handover/ports.csv). Loss is normalized by squared
input current. The model omits active loads, switching, device curves,
inter-board wiring, thermal feedback and actual fuse behavior.

[Five fresh disarmed starts](handover/groups.json) returned 269 names
by default, 273 with the planner selected, 271 with sensor groups,
274 with the bus group and 280 together. All 11 previously missing
names were observed. A [second rebuild](handover/replay.json) reproduced
the five inventories exactly. The host simulator executables had different
hashes. The [follow-up](OFFLINE.md) isolated two embedded source paths and obtained byte-identical host builds. This comparison is independent of
the byte-matched embedded image. The [eight overlay checks](handover/encoding.csv)
compare archived values with observed storage types, using the union
of the two relevant inventories where the planner is off. They flag no
unrepresented names or storage range failures. Float rounding remains
visible. The [subsequent study](OFFLINE.md) loaded complete combinations in isolated SITL. Target behavior remains untested. See the [four firmware questions](handover/firmware.csv).
The two linker outputs match the archived binary. Startup remains unverified.

## E and F · Purchasing, records and release

The qualification form covers 89 candidate sites and the separate R8
hold. The eleven alternative fastener listings include pack counts,
surplus and individual source links. For example, [LILY Bearing's
91292A114 comparison](https://www.lily-bearing.com/products/jbcjcabbe/)
is an alternative listing. Verify profile, grade and currency. No sample
is included in the purchasing total. All 91 unpriced order lines still
need quotes. The assembly form excludes inactive Here4 part 2333 from
the F9P steps. Check FAST-014, FAST-015, FAST-024 and FAST-036 separately.
Review vendor models, recovered libraries and native distribution notices
before redistribution. The [OCP source license](https://github.com/CadQuery/OCP)
alone cannot settle terms for the bundled binaries.

The 13 hazard reviews map to the 15 application questions and identify
review roles. No jurisdiction, equipment, product, site, maintenance
schedule, independent approval or field result was supplied. Keep the
agricultural application on hold.

For returned records, set RUN to the extracted package's `reference`
directory, FORMS to a copy of the complete `records` directory and use
new output directories. Run the tools from the matching source checkout.
Keep the mass ledger as a reference. Review forms accept `submitted`,
`blocked` or `not applicable` with evidence, reviewer, ISO date and
optional expiration. Leave unanswered records blank. Each fit row needs
nonnegative adverse contributions for both parts, mounting and thermal
effects, required gap, basis and reviewer. A zero is an explicit assumption.

```sh
python -m quiver.handover --run "$RUN" --returned "$FORMS" --output build/returned-review
python -m quiver.fit_budget "$FORMS" --output build/returned-sheets
python -m quiver.stack_study "$RUN" --supplement "$FORMS/supplement.csv" --output build/returned-stack
python -m quiver.desk_records "$RUN" --returned "$FORMS" --output build/returned-assets
```

Open Handover and load `build/returned-review/summary.json` to review
the counts locally. This checks revision and row totals. It grants no
approval. Follow [the desk instructions](DESK.md) for the other forms.

## Reproduction

Run `verification/reproduce.sh` from the checkout for a new Linux Python
3.12 environment and focused checks. The desktop ZIP contains the review
snapshot. The full source checkout and optional tools are required for
regeneration. Set BOARDS to the KiCad XML output folder, CONTACTS to the
battery-fit directory with the three STEP intersections and MARGIN to
the new margin-study output. Follow [the clearance commands](CLEARANCE.md)
and [desktop commands](DESK.md) for their input builds.

```sh
python -m quiver.handover
python -m quiver.contact_limits "$CONTACTS" --output build/witness.csv
python -m quiver.contact_limits build/witness.csv --native "$RUN" --output build/native.csv
python -m quiver.desk_geometry "$MARGIN" --pockets --output build/margins.csv
python -m quiver.passive_board "$BOARDS" --output build/passive
python -m quiver.sitl_review --groups --expanded --catalog --python "$WAF_PYTHON" --output build/inventory
```

The simulator command requires the verified pinned source and the Waf
environment. The CI job checks recorded CAD, layout, firmware and
simulation evidence, then runs the tests and contour export. It does
not run KiCad, the full firmware rebuild or the physical validation plan.
