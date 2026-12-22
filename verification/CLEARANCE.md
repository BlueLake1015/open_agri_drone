# PT3 clearance study

22 December 2026 · **HOLD for manufacture and operation**

This F9P profile revisits the nine interference pairs from the previous
interface study. The source assembly, PCB projects, procurement quantities
and operating parameters remain unchanged. The separate KiCad candidate
is independent of the mechanical assembly, which still uses the original
populated board model.

## Mechanical results

The [scan](clearance-study/summary.json) covered all 3,240 pairs of 81
instances. Six previously overlapping pairs cleared and none were added.
Three [pairs](clearance-study/pairs.csv) remain in [23 regions](clearance-study/regions.csv).
Every remaining pair includes battery 3410.

| Component against battery | Regions | Summed intersection, mm³ |
| --- | ---: | ---: |
| 2312 battery board mount | 1 | 664.3704 |
| 2313 cover | 3 | 1,176.1930 |
| 3320 populated board | 19 | 1,050.8952 |

These are pairwise sums. They cannot establish mating engagement, retention,
sealing, insertion clearance or tolerance. The trial kept the same pack pose.

The separate battery inspection reproduces all 23 region bounds at six
decimal places in millimetres. Two curved contact volumes differed by up
to 0.000031 mm³ between the serial and parallel CAD calculations. Packaging
checks matching solid IDs, bounds and volumes within 0.000001 mm³ absolute
or one part per million relative. These are comparison tolerances only.
The optional STEP views of the intersections retained 23 valid solids.
The largest volume change after reimport was 0.0111 mm³ or less on
3320. The package checks each part sum against a 0.01% exchange limit
and records the differences in `battery-fit/roundtrip.csv`. Use the native
measurements for comparisons.

The five [local reliefs](clearance-study/reliefs.csv) removed about 0.69 mm³
from 2312 and 48.81 mm³ from 2313. The volumes come from local tool intersections.
A whole-body volume difference lost precision for small cuts on curved
shells. Replaying the local checks preserved both exported BREP files
byte for byte. Each remained a single valid solid with
all ten or six complete bores, respectively. Two pockets address the guides,
two address the arm connectors, and a tilted cut follows the right enclosure
edge. That last cut addresses a very small nominal overlap. Recheck the
datum and seal before considering a material change. The prototype needs
wall, stiffness and ingress review.

Five lower screws embedded in 2311 were replaced **in the comparison only**
by cylinders enclosing a nominal head and shank. The example uses a
5.7 mm diameter and 1.65 mm head height from the
[Accu M3×6 button screw](https://www.accu.co.uk/socket-button-screws/8101-SSB-M3-6-A2).
The two closest beam axes had 3.147136 mm available, giving a 0.297136 mm
nominal radial margin. The proxy omits thread, fillet, drive and bearing
details. FAST-014 remains the specified flanged screw. Resolve bearing area,
rubber compression, head type, preload and FAST-024 insert depth before
substitution. The 2311 printable body is unchanged.

## Battery and PCB

The STEP assembly carries a Tattu 4.0 30 Ah v2 label. The
[Molex pack listing](https://gensace.de/products/tattu-4-0-30000mah-53-2v-35c-14s1p-lipo-battery-pack-with-molex-plug)
identifies TA430K14S35MHV. The [ACES variant](https://gensace.de/collections/tattu-4-0/products/tattu-4-0-30000mah-53-2v-14s1p-35c-lipo-smart-battery-pack-with-aces-plug)
is TA430K14S35XHV. Neither SKU has been confirmed against the assembly.
The Molex listing gives approximately 333 × 237 × 93 mm. The assembled CAD
envelope including protrusions measures 331.59 × 251.00 × 145.43 mm in
length, width and height. These extents need common supplier datums.

The [Molex 46437 drawing](https://www.molex.com/content/dam/molex/molex-dot-com/products/automated/en-us/salesdrawingpdf/464/46437/464379201_sd.pdf)
shows a six-circuit 46437-9206 with 60 holes and lists 46562-9206 as a vertical
mate. The pack listing calls its connector 46562-2657. Arrow's
[PT2 report](https://www.arrowair.com/docs/project-quiver/Engineering-Reports/PT2-Engineering-Report)
uses that number for a combination of 46562-9206 and 46562-9306 on the
earlier 3.5 pack. The [guided receptacle drawing](https://www.molex.com/content/dam/molex/molex-dot-com/products/automated/en-us/salesdrawingpdf/465/46562/465629310_sd.pdf#page=2)
distinguishes one and six circuits. The PT3 instructions and the CAD
identify different guide donors, 46437-9301 and 46437-9306. The older report
explains the numbering without confirming the 4.0 mating stack. Obtain the
exact assembly drawing, connector revisions, board finish and approved
termination process before changing 3320 or its mount.

The [120-site inspection map](clearance-study/holes.svg) uses the battery
board's plot origin and positive Y up. It identifies the two 60-hole arrays
by connector, contact and site index. The CAD drill entry is 1.20 mm.
The [product specification, section 7.1](https://www.molex.com/content/dam/molex/molex-dot-com/products/automated/en-us/productspecificationpdf/464/46436/PS-46436-100-001.pdf#page=17)
distinguishes the 1.15 mm drill reference from finished diameters for tin
(1.02 ± 0.05 mm) and OSP (1.04 ± 0.05 mm). Use the actual documented finish
and finished measurements. Neither has been assumed.

### Separate 3310 main board

The [candidate record](clearance-study/candidate.json) covers the seven
position changes and LED3 routing trial, five restored courtyards, the native
footprint export and one R8 metadata hypothesis. KiCad 9.0.9 reported zero
ERC or DRC warnings or errors. The candidate matched all 399 schematic nets,
842 pins, the expected 157 placements including the seven moves, and all
892 plated and 32 non-plated drill commands. The active main board still
has seven library warnings and five errors in the separate courtyard projection.

The candidate retains the visible R8 value of 100 kΩ, aligns the conflicting
legacy and Yageo fields in both files and removes the stale unit price.
The battery board has a similar SDO branch. The
[TSYS01 pin description](https://www.farnell.com/datasheets/2792410.pdf#page=4)
assigns I²C address selection to CSB. SDO is the SPI output. This does
not establish the correct resistance. Confirm R8, jumper population, F5,
D6, J53, LED3 routing and connector access before changing the source project.

Two independent KiCad refills produced different polygon vertices despite
matching drill commands and checks. For exact layout replay the command
below restores the 54 archived zones after verifying each definition and
then checks the entire layout hash. The compressed zone file is a text
snapshot of this candidate only. A fresh refill can still be studied by
omitting the replay option. Fonts may substitute on export.

## Harness and sourcing

The [28-harness comparison](clearance-study/harnesses.csv) separates
repeated source contacts, conflicting destination assignments, terminal
ranges and missing evidence. The 127 recorded pin rows cover 26 harnesses.
HAR-0027 and HAR-0028 have external endpoints. The existing guide audit
flags 21 harnesses. All require physical inspection.

- HAR-0008 through HAR-0011 each map a signal and ground to the same numbered
  destination in the inherited table. The peer numbering needs confirmation.
- The [Molex housing drawing](https://www.molex.com/content/dam/molex/molex-dot-com/products/automated/en-us/salesdrawingpdf/204/204523/2045231201_sd.pdf#page=3)
  lists 26–30 AWG for the terminals, while Phoenix
  [1704857](https://www.phoenixcontact.com/en-mx/products/pcb-connector-ptsm-05-4-p-25-wh-1704857)
  and [1704859](https://www.phoenixcontact.com/en-mx/products/pcb-connector-ptsm-05-6-p-25-wh-1704859)
  list 20–24 AWG. No direct wire size satisfies both ends of HAR-0012
  and HAR-0013. HAR-0014 has a separate splice and cable issue.
- HAR-0003 and HAR-0017 kit entries fall short of even one listed cut by
  6 mm and 295 mm respectively. The gauge issues for HAR-0001, HAR-0015
  and HAR-0017 also remain open.

The [stock comparison](clearance-study/stock.csv) found seven explicit
1704857 kit entries versus eighteen BOM plugs, and no explicit 1704853 kit
entry versus one in the BOM. Confirm spares and omitted kits. The other
two PTSM counts match. The [Step 12 table](clearance-study/fasteners.csv)
shows how the FAST-015 order changes if supplied kits include screws.
Eight locations are distinct. Four separate screws cover them only if
four are already supplied. The [Step 20 groove](clearance-study/seal.json)
has eight straight and eight curved segments along each lip. Both imply a
1,091.72 mm centerline. Allowances and seal stock length remain open.

The [24 candidate price samples](clearance-study/candidates.csv) cover 89
schematic references and 91 installed placements. Thirteen sampled price
breaks exceed the corresponding installed quantity. The Canadian store
amount stays separate from US samples. No candidate is qualified. The
four Phoenix samples total USD 50.50 at BOM quantities. Two illustrative
1 kg rolls would cost USD 39.98 at the sampled price before waste, supports,
labor or qualification. These are comparison amounts only. The historical
subtotal remains USD 6,501.36 with 91 unpriced order lines.

## Mass and engineering studies

The [individual table](clearance-study/instances.csv) covers 43 instances.
The [grouped budget](clearance-study/budget.json) covers 52. With 13
[print estimates](clearance-study/printing.json) the 20% fill case totals
18.913 kg for 65 of 81. Nine additions are sensitivity assumptions. Four
sleeves use 0.04 g/cm³ foam, three attachment plates use 2.7 g/cm³ across
all modeled solids and two latches use 7.9 g/cm³ across all modeled solids.
Check mixed materials and foam grade before relying on any estimate.

The [nine distribution cases](clearance-study/distribution.json) omit
16 CAD instances, embedded fasteners and other unmodeled items. The
[one-gram table](clearance-study/one-gram.csv) gives the change in centroid
and inertia for one gram distributed uniformly in one omitted instance
at a time. Each case recomputes the shift to the new center. These changes
are not additive for finite masses. Do not infer payload capacity.

- The [thermal fixture](clearance-study/thermal.json) uses three mesh sizes,
  a 0–1 K differential cycle between fixed X grips, one transverse anchor,
  plane stress and illustrative expansion of 23 microstrain/K. The final
  mesh change in area-weighted RMS stress range was below 0.3% on all
  plates. Local peaks changed by up to 9.34%. No service temperatures,
  bending stresses or aircraft boundary conditions were supplied.
- The [36 harmonic responses](clearance-study/harmonic.csv) compare direct
  and modal solutions for three spring ratios, three assumed damping ratios
  and four frequencies including static. These describe the reduced fixture.
- The [30 isolated RC transients](clearance-study/pulls.csv) use the R12
  and R13 schematic nets, assumed lumped capacitance and resistor tolerances.
  ngspice and the independent 30–70% times agree within 0.01%. No full bus,
  high-current, power integrity or fault behavior is qualified.
- The fatigue calculator accepts a matched stress-range curve and counted
  cycles, interpolates in log space and rejects extrapolation. It follows
  the [linear accumulation model](https://tfaws.nasa.gov/wp-content/uploads/TFAWS19-ID-11-Paper.pdf#page=6).
  Only synthetic fixtures were tested. Load order, joint details, environment,
  material grade and mean stress matter. No service life has been assigned.

## Firmware

[Two disarmed simulator starts](clearance-study/sitl.json) checked 66
fields including ATC, AHRS and EK3. All trial values read back within
tolerance. The [host probe](clearance-study/branches.json) compiles the
pinned source classification predicates and voltage expressions in isolation.

- MOT_PWM_TYPE 10 has no explicit switch case. The fallback selects the
  normal mode, while both the normal and digital predicates return false.
  A stored value does not establish a supported setting.
- MOT_BAT_VOLT_MAX and MOT_BAT_VOLT_MIN still exceed the metadata ranges.
  The extracted guard resets for zero synthetic voltage and passes at the
  archived minimum. The floor expression leaves this minimum unchanged.
- The only named WP_RESET occurrence outside line comments in the searched
  libraries and Copter sources is the declaration. The two inspected
  consumers reference other flags. This cannot exclude indirect use.

All four configuration decisions remain open. No target firmware, archived
parameters or hardware outputs were changed.

## Repeating the work

Run from the repository root with the project environment and KiCad 9.
The native trial needs KiCad Python bindings. The plate job needs the
optional FEA dependencies, the transient check uses ngspice, and the
firmware jobs use the verified source checkout and the Waf Python
environment. The parameter probe needs a C++17 compiler.

Use new destinations. Both variant commands return 1 for reviewed open
findings and print their completed directories. Set MECH and BOARDS to those
two directories, respectively. A terminated build without a completed
directory is incomplete.

```sh
python -m quiver.variant build clearance-study --viewer --interference --jobs 6 --distribution
python -m quiver.variant build clearance-study --boards --board-fit --battery-fit --joints
MECH=build/variants/clearance-study/REPLACE_WITH_FIRST_RUN
BOARDS=build/variants/clearance-study/REPLACE_WITH_SECOND_RUN
python -m quiver.native_trial --recorded-fills --output build/native-comparison
python -m quiver.mass_response "$MECH" --output build/one-gram.csv
python -m quiver.seal_review --output build/seal.json
python -m quiver.supply_review --output build/supply-comparison
python -m quiver.thermal_cycle --output build/thermal.json
python -m quiver.response "$BOARDS/boards/battery_pcb.xml" --output build/response
python -m quiver.sitl_review --python build/sitl-env/bin/python --output build/expanded --expanded
python -m quiver.parameter_probe --output build/branches.json
python -m quiver.inspection_review "$MECH/geometry" --output build/inspection-form
python -m quiver.clearance_package "$MECH" "$BOARDS" build/native-comparison --output build/clearance.zip
```

The package combines matching builds with the archived independent studies.
It checks both design manifests, contact records, the native layout, selected
audit files and geometry worksheet before packaging. The spreadsheet for
quotes remains separate from the sample prices. Inspect changed outputs
before refreshing the evidence. File consistency does not establish approval.

For returned inspection records, preserve the worksheet order, identity
columns, nominal dimensions and hashes. Supply positive magnitudes for the
two tolerance offsets or zero, an acceptance basis, measured dimension,
uncertainty, instrument, reviewer, date and evidence location. The 120
connector rows have blank tolerance and nominal cells by design. Document
the verified finish and select `--finish tin` or `--finish osp` only when
applicable. Run the inspection command again with `--returned FILE` and a
new output directory. The checker distinguishes missing data, intervals
outside limits and uncertainty intervals crossing a boundary. The overall
disposition stays HOLD. X and Y circle coordinates are references only.

For a separate fatigue study use
`python -m quiver.fatigue curve.csv spectrum.csv --output build/damage.json`.
Both CSVs require `condition,source,range_mpa`. The curve adds
`cycles_to_failure` in order of increasing stress range. The spectrum adds
`cycles`. Use a common condition identifier for a documented material,
finish, joint, environment and cycle definition. No aircraft curve or
load history is bundled.
