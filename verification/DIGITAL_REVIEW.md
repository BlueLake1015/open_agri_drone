# Quiver PT3 digital design review

22 December 2026 · Dev-Kit with F9P · **Review only. Fabrication remains on hold.**

The [combined profile](../profiles/integrated-review/profile.yaml) is a reversible experiment.
The [main-board spacing copy](main-spacing.json) and [enclosure example](../profiles/enclosure-review/profile.yaml)
are separate trials. The four source layouts, controller packages and original STEP files remain unchanged.
See the [remaining work](OPEN_ITEMS.md) and [commands for the viewer](../profiles/README.md#combined-review-and-offline-3d-editor).

## Mechanical findings

The [scan](integrated-review/summary.json) evaluated all 3,240 pairs of 81 placed instances.
Of 198 candidates, 22 have measurable overlap in [47 regions](integrated-review/regions.csv).
No pair comparison was incomplete. A row-by-row comparison with the
[earlier scan](fit-review/pairs.csv) found exactly one changed row in the
[new results](integrated-review/pairs.csv). The 2311 mount and 3310 board went from
3.2204794 mm³ to zero under the [seven-lead assumption](lead-fit/leads.csv).
The assumed 0.5 mm protrusion is a CAD input only. Lead variability and solder remain unmodeled.

The bottom plate and its board moved together by 0.0804 mm in Y with the original spacer
depths. The [bolt patterns](integrated-review/spacers.csv) align to within 0.000037 mm in CAD.
All [four substrates](integrated-review/substrates.csv) match within the numerical comparison
limits and the [18 support comparisons](integrated-review/mounts.csv) found no volume clashes.
This excludes tolerances, contact compression, joint preload and wiring.

Three battery interfaces still account for [23 regions](battery-fit/contacts.csv), all on
battery solids 17 and 18. The [placed envelope](battery-fit/envelope.csv) is approximately
331.59 × 251.00 × 145.43 mm in Y, X, Z order, including protrusions. The
[Gens ace Molex variant](https://gensace.de/products/tattu-4-0-30000mah-53-2v-35c-14s1p-lipo-battery-pack-with-molex-plug)
lists approximately 333 × 237 × 93 mm, 11.5 ± 0.2 kg and plug designation 46562-2657.
The [ACES variant](https://genstattu.com/tattu-4-0-30000mah-53-2v-14s1p-35c-lipo-smart-battery-pack-with-aces-plug/)
shares the capacity and series count. The BOM omits the plug revision. The catalogue
does not define the CAD datum, protrusions or mate geometry. This comparison cannot
identify the pack, define cuts or confirm a mate for J9/J10.

The offline viewer loads 81 meshes and allows part, family and contact-pair isolation.
It rounds display coordinates to 0.05 mm. The tested export omitted one 0.20022 mm²
battery surface during tessellation. The interference solver used the solid models before
display tessellation. Small overlaps can be invisible in the viewer.

## Electronics and harnesses

- The [source checks](README.md#board-checks) have seven warnings and no KiCad errors.
  Projecting five missing courtyards still yields [five conflicts](courtyards.json).
  The spacing trial clears them with unchanged drilled pads. With the EasyEDA archive
  active, the trial has three capacitor warnings. On identical artwork with a native
  KiCad export of that archive it has zero. All six C9/C10/C12 pads match both sources.
  The original library remains active and no rules were suppressed.
- The [placement review](populated/centers.csv) uses all 1,607 imported 3310 solids.
  Four inferred groups have top-side solid centers within 0.03 mm of their original
  footprint origins. [Local distances](populated/neighbors.csv) exclude the substrate
  and internal group pairs. The F7 gap to solid 371 decreased from 1.061829 to
  0.679991 mm. No volume clash was measured for the four groups. D6, F5 and J53
  remain unassigned. An offset footprint origin can explain a center difference.
  No designator-to-solid mapping is available. The comparison moves only the four
  groups and cannot clear the seven-part trial or establish connector engagement.
- The [circuit table](circuits.csv) joins schematic nets to 89 candidates and the
  R8 hold. 85 records match the expected 0805 pad count, local centers and sizes.
  Five special footprints require separate review. For 19 capacitors, the ratio
  is named nominal rail voltage divided by catalog voltage. For 13 LED resistors,
  it is the dissipation with the LED anode grounded at minimum resistance
  (nominal × 0.99), divided by 0.125 W. These arithmetic checks exclude DC bias,
  temperature, transients, fault energy and actual loading. No part is qualified.
- Main R8 terminates at the TSYS01 SDO net and the normally open JP5 branch.
  The [sensor pin table](https://xonstorage.z8.web.core.windows.net/pdf/teconnectivity_tsys01_apr22_xonlink.pdf#page=4)
  identifies SDO as the SPI output. This alone cannot select between the [conflicting
  values](resistor-values.csv). The 100 kΩ candidate remains on hold.
- The [kit check](harness-stock.csv) finds lengths below a single cut on HAR-0003
  and HAR-0017. Eleven additional kits need clarification on per-wire versus total
  lengths. Thirteen IDs lack a recognized cut table, including preassembled cables.
  HAR-0003 W2 and W3 have [potential links](harness-ties.csv) at both ends if
  battery R2 and main R33 are populated. Confirm stuffing and signal intent before
  treating those channels as independent. The [21 documentation flags](harness.csv)
  are separate from length accounting.

## Weight, mechanics and firmware

The [mass study](integrated-review/mass.json) covers 28 instances totaling 14.066 kg.
The [alternate budget](integrated-review/budget.json) adds four complete
[Hobbywing G2 sets](https://www.hobbywing.com/en/uploads/file/20250908/30e4cda2632c2286f9cadaf70812d6f2.pdf#page=1)
at 748 ± 10 g including cables and props and one [S2L](https://www.dfrobot.com/product-2617.html)
at 190 g. The subtotal is **17.248 kg across 37 instances**. The [upstream report](../docs/Engineering-Reports/Dev-Kit-Engineering-Report.md)
lists 790 g per set and refers to an S2 sensor. The grouped estimate follows
the BOM supplier variants. It retains the earlier 11.4 kg battery assumption.
44 modeled instances plus unmodeled items are excluded. Group data do not provide
additional centroids or inertia. Neither result is a whole-aircraft weight.

The isolated [upper](plate-modes/1111.json), [middle](plate-modes/1112.json)
and [lower](plate-modes/1113.json) plate studies calculate three in-plane
modes with both translations fixed at the minimum-X grip. A separate steady
conduction calculation imposes a unit temperature difference between X grips
and insulates the remaining boundary. Conductance divided by conductivity is
reported in metres. The assumed properties and meshes are recorded per plate.
The first lower-plate mesh pair differed by up to 10.44% in frequency.
Two more refinements reduced this to 1.40% on the last pair. Modes are sorted
by frequency. These studies exclude bending, joints, fatigue, actual heat sources
and aircraft dynamics.

The [firmware checks](firmware-build/README.md#host-regression-and-read-only-linker-trial)
cover 936 passing native test cases and a separate read-only linker trial.
Both builds reproduced the archived image. The trial preserved the constructor
table type and removed the RWE load segment. Controller operation remains untested.

## Reproduction and inspection

Run from the root with the [workspace environment](../START_HERE.md) active.
Use fresh output directories. KiCad 9 is required for the electrical exports.
The spacing tool needs matching KiCad Python bindings and the plate study
uses the optional fea dependencies. The board audit and populated review return
1 while findings remain. Run independent commands separately.

```sh
python -m quiver.board_review
python -m quiver.board_spacing --output build/main-spacing-review
python -m quiver.populated_review --output build/populated-review
python -m quiver.board_proofs --output build/inspection-boards
python -m quiver.plate_modes --step src/quiver/airframe_structure/plates/steps/1113_lower_plate.step --refine --output build/lower-modes
```

For 1111 and 1112 omit `--refine` and select the corresponding source.
The [board proofs](board-proofs.csv) compare 297 placement rows to active layout
positions, sides and rotations. 27 footprints are excluded by layout settings.
Drill reports and SVG maps cover all four boards. Font substitutions for Arial
and Karla remain visible. Back views use the front coordinate frame. Placement
lists include unapproved population choices. The two F9P parts exports
each include 203 blank inspection rows. Neither export
approves manufacturing. Historical production archives predate local artwork changes.
