# Four interface questions, decided here

These four were drafted as questions to send to Arrow. We decided them
ourselves instead.

Three turned out to be answerable from Arrow's own published files, which are
already in this repository — the board sources under `src/pcb/` and the PT3
engineering report. The fourth has no answer to give, and that is the finding:
nobody has calculated or tested it, Arrow included, so asking would have
returned the same silence a month later.

Each section says what we decided, what the decision rests on, and what would
overturn it. Where a number came from a measurement of the CAD or a line in a
datasheet, it says which.

| # | Question | Decision | Rests on |
| --- | --- | --- | --- |
| 1 | What load can the bottom port carry? | No rating exists. Design to 7.2 kg and let the hang test be the rating. | The load path is an unrated COTS clamp on a printed spacer; Arrow lists the analysis as future work |
| 2 | Molex or ACES plug on the 20 Ah pack? | **Molex.** Order the Molex variant. | The battery board carries two Molex EXTreme Ten60Power connectors and no ACES footprint |
| 3 | Is the demand line 3.3 V or 5 V? | **3.3 V**, and nothing in the aircraft can change it. | No buffer or level shifter exists anywhere between the flight controller and the port |
| 4 | Main board R8, 100 kΩ or 10 kΩ? | **10 kΩ.** The part code wins. | The retained Altium value and the part code both say 10 kΩ, and R8 is out of circuit behind an open jumper anyway |

---

## 1. The bottom port has no load rating, and asking would not have produced one

### What the load path actually is

Measured from the STEP files in
`src/quiver/supporting_structure/attachment_interface/steps/`:

The spray unit's deck clips into **2112**, the quick-release interface plate —
a 50 × 16 × 50 mm aluminium body carrying a pair of press-pin buttons, pins
4 mm across, on four springs. 2112 is held by four M3 screws that pass right
through **2131**, a 3D-printed PETG-CF block of 50 × 55 × 30 mm, on a
15 × 23 mm pattern. Four more M3 screws run through the same block's full
30 mm on a 38 × 38 mm pattern, into the aircraft's lower plate. The printed
block is the "3 cm extension adapter" the PT3 report describes as improving
clearance from the body.

So a hanging payload puts both sets of M3 screws in tension and the printed
block in compression. PETG in compression over that area is not the worry. The
unknowns sit at either end of it.

### Why there is no number to ask for

**2112 is a bought part with no datasheet.** The parts list sources it from
Alibaba at USD 34 as a "Quick Release Clip Plate Clamp" — a generic camera and
gimbal clamp, bought without a published load rating. Arrow cannot certify a
rating for a part they bought the same way we would.

**The printed spacer has never been analysed.** Arrow's PT3 engineering report
puts it plainly in its future-work section: *"Performing finite element
analysis and destructive testing on 3D printed structures will validate the
weight reduction strategy."* That work has not been done. The airframe section
says the CAD was "informed by mechanical reasoning, lessons learned from past
prototype failures, and FEA insights", which is not a rating either.

What Arrow does publish is a design intent, not a limit: 25 kg maximum take-off
mass with "5-8 kg of payload capacity" over three interfaces, in
[the overview](../docs/index.md) and on the repository front page. The Dev-Kit
report's figure for the 20 Ah pack is 7.45 kg of payload. The spray unit at
7.2 kg sits at the top of that band.

### What we decided

Design to 7.2 kg, treat the published 5-8 kg as intent rather than as a rating,
and **make the hang test the rating**. It stops being a sanity check and
becomes the thing that authorises a first flight. Three changes follow from
that:

**The hang test now runs for 30 minutes, not 5.** The failure mode a printed
thermoplastic actually has under a steady load is creep, and five minutes does
not see it. The test holds 22 kg — three times the full unit — and now holds it
long enough to matter, with the gap between the quick-release halves measured
at the start and at the end. It is step 10 of the build guide's pre-flight
tests and [check 4.5](../docs/Operations/Spray-Unit-Test-Sheets.md#sheet-4-fitting-the-unit-to-the-aircraft)
on the printable sheet.

**The four M3 screws through the printed block get re-torqued** after the first
three flights. PETG relaxes under bolt preload, and a joint that loses preload
starts to work loose rather than to break.

**The tethers are specified properly.** They were "either 5 mm wire rope or
25 mm webbing", 300-400 mm, each rated 2 kN. Those two are not
interchangeable, and the arithmetic says so.

### The tether arithmetic

If the quick release lets go, the tether has to arrest 7.2 kg after whatever
slack it was left with. Treating the tether as a linear spring and balancing
energy, `m·g·(s + x) = ½·k·x²`, with `k` taken from the stated elongation at
the 2 kN rating and a 350 mm sling:

| Slack when it lets go | 25 mm webbing, 10 % stretch at 2 kN | 5 mm wire rope, 1.5 % stretch |
| --- | --- | --- |
| 50 mm | 0.71 kN | 1.7 kN |
| 100 mm | 0.97 kN | 2.4 kN — over the rating |
| 200 mm | 1.34 kN | 3.4 kN — over the rating |
| 350 mm | 1.75 kN | 4.4 kN — over the rating |

Webbing absorbs the drop; wire rope does not. With wire rope, a 2 kN tether is
already over its rating at 100 mm of slack, which is less slack than anyone
would leave by eye.

So: **webbing only, and the slack is capped at 100 mm.** The parts list and the
build guide now say both. One tether is assumed to take the whole load, because
two will not share it equally; the aircraft and the deck are treated as rigid,
which is conservative; and the numbers ignore the carabiner and the stitching,
which are where slings usually fail.

### What would overturn this

A published rating from Arrow, if one ever appears. Or the hang test itself —
if 22 kg moves the joint, opens the gap, or marks the printed block, the tank
gets smaller and this stops being a 5 litre sprayer.

---

## 2. The plug is Molex

### The evidence was already in the repository

The battery board is `src/pcb/battery_pcb/Front_PCB.kicad_sch`, and its readme
says the files are current as of V1.3, "the board on the Dev-Kit aircraft". It
carries two connectors for the pack, J9 and J10, both with footprint
`Snapeda:CONN_SD-46437-9000_06_MOL` and value `464379206` — Molex
**EXTreme Ten60Power**, 6 circuits, right-angle, press-fit.

Reading the pads off `Front_PCB.kicad_pcb`:

| Connector | Power circuits | Signal circuit |
| --- | --- | --- |
| J10 | `/BAT_+` on pins 2 to 6 | `/CAN_H` on pin 1 |
| J9 | pins 1 to 5 onto the board's negative terminal node, `Net-(J8-Pad1)` | `/CAN_L` on pin 6 |

Five circuits in parallel for current and one for a CAN line on each
connector — the arrangement a smart pack with a CAN BMS uses. **There is no
ACES footprint anywhere on the board.** The known-issues list had already cited
the same Molex drawing, SD-46437-9000, over the plated hole size for these very
connectors.

### What we decided

Order the **Molex-plug variant** of the Tattu 4.0 14S 20 Ah. Gens ace list the
Molex and ACES packs as separate products with separate SKUs, so this is a
choice made at the moment of ordering and expensive to undo.

Two notes for whoever places the order. The listings disagree about the
discharge rating, 25C on some and 35C on others, for what appears to be the
same pack — confirm it against the seller's own specification before paying.
And one distributor quotes a 28-week factory lead time on a sibling part in the
same Molex family, so if the battery board ever needs a replacement connector,
that is not a part to order in a hurry.

### What would overturn this

Nothing short of the Dev-Kit arriving with a different board than its own files
describe. The check costs nothing: compare the plug on the pack against the two
6-way blade connectors on the battery board before connecting anything.

---

## 3. The demand line is 3.3 V, and no part of the aircraft can change it

### Traced across the three boards between the flight controller and the port

The spray unit reads `FMU_CH1`. Following that net from the flight controller
to the bottom port:

* **FC PCB** — the Pix32 v6's carrier holds no logic of any kind. Its entire
  parts list is connectors, ferrites, resettable fuses, a Schottky and two
  transient suppressors, and both suppressors sit on 5 V rails
  (`/VDD_5V_PERIPH` and `/VDD_5V_HIPOWER`), not on any signal.
* **Main PCB** — `FMU_CH1` passes through. There is no buffer, level shifter or
  logic gate in the board's part values at all.
* **Attachment PCB** — two Molex 207760-1281 connectors and power flags.
  Nothing else on the board.

The port pin is therefore the Pix32 v6's own pin, less the drop in the wiring.

### What we decided

**3.3 V.** The repository settles the aircraft half of this completely: whatever
the module puts out arrives unchanged. The remaining half is the Pixhawk
convention rather than a line we read off a datasheet — FMU PWM outputs are
3.3 V logic, and the same pins drive DShot, which is a 3.3 V protocol. Holybro's
own page does not state the level, so treat this as a strong convention and not
a quoted figure.

It does not need to be better than that, because nothing turns on it. D9
already makes the demand input safe either way, and a module that turned out to
drive 5 V would cost about 1.4 mA through D9 on each pulse. Check it with a
scope at bring-up if you want certainty.

Worth noting that this was never really Arrow's question. The level is a
property of a Holybro module; Arrow's three boards only pass it along. Holybro
could answer it; Arrow could only repeat what we just read off their files.

### Two things the tracing turned up that we did not expect

**The line is unbuffered from the flight controller to the payload.** There is
nothing between a wiring mistake on the spray unit and the flight controller's
pin except D9. That raises D9's value rather than lowering it, and it is the
reason the clamp stays even though the 5 V case now looks unlikely.

**Our input has to stay light, and it is.** The optocoupler draws at most
1.4 mA through R3, comfortably inside what the processor pin sources — but
because the line is unbuffered, that budget is the flight controller's, not a
buffer's.

---

## 4. Main board R8: fit the 10 kΩ, and it changes nothing

### What R8 does

R8 sits between IC1's SDO pin and JP5. IC1 is a **TSYS01** temperature sensor
wired for I²C — both `/I2C1_SDA_GPS1_MAG_LED` and `/I2C1_SCL_GPS1_MAG_LED` are
connected — and on that part SDO selects the I²C address. JP5 is a solder
jumper to ground, and the footprint fitted is `SolderJumper_2_Open`.

So on a board built as drawn, **JP5 is open and R8 is connected at one end
only**. It does nothing. It enters the circuit only if someone deliberately
bridges JP5 to move the sensor to its other address.

### It is two records against one, and the two are the older ones

[resistor-values.csv](baselines/resistor-values.csv) keeps, beside each KiCad value, the
Altium value text retained on the same symbol from the design this board was
converted from. For R8 that retained value is **`10K`**. So the original
Altium drawing said 10 kΩ, the part code `RC0805FR-0710KL` says 10 kΩ, and only
the KiCad value text says 100 kΩ. That is the shape of a conversion typo, not
of a design change.

### What we decided

**Fit the 10 kΩ.** A pull-down that holds an address select should be the
stiffer of the two candidates, not the weaker, and `RC0805FR-0710KL` is what
the parts list orders — so a board built from this repository's BOM already has
the right part on it.

We deliberately did **not** patch Arrow's schematic. The value text is wrong,
but the resistor is out of circuit behind an open jumper, the BOM is right, and
editing an upstream board would mean regenerating that board's production
outputs over a part that does nothing. The record flags it; the build is
correct either way.

Nothing of ours is affected. The spray unit does not read the TSYS01.

---

## What this changed in the build

| File | Change |
| --- | --- |
| `bom/3000-equipment.yaml`, item 3410 | Order the Molex-plug pack; the open question is closed |
| `bom/5000-spray-unit.yaml`, item 5208 | Webbing only, no wire rope, slack capped at 100 mm |
| `bom/5000-spray-unit.yaml`, item 5207 | Points here rather than at an unanswered question |
| `docs/Operations/Spray-Unit-Test-Sheets.md` | Hang test runs 30 minutes, gap measured before and after |
| `docs/Manufacturing/Spray-Unit.md` | Tether slack, re-torque after the first three flights |

Arrow's own board files are untouched. R8 is resolved in the build, not in
their schematic.

---

## The fuse question is no longer Arrow's either

The [board decision note](spray-board-decisions.md) used to hand the fuse
breaking-capacity question upstream, on the grounds that Arrow fuse the same
branch the same way and the fix belonged at the battery tap. That reasoning is
now closed in the same note, and the short version is that it did not survive
contact with the parts. A cartridge rated 1,000 A at 72 V DC does exist and
costs a dollar, but its melting I²t is the same order as the chip fuse Arrow
have upstream of it, so there is no saying which opens first — and if ours
loses, the failure moves into the aircraft instead of out of it. The protection
against a short is now how the cable is run, not what is in series with it.
