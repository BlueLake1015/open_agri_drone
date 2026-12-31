# Spray control board, review of revision A

Reviewed 2026-12-31 against `src/pcb/spray_pcb` at commit `a11f79a`, using the
schematic netlist, the board file, KiCad 9's rule checker and the component
datasheets named below. **Findings 2 and 4 were then fixed in the same draft**,
on the same day and before anyone ordered a panel; the two entries below say
what changed and what the parts now do. The board is still revision A because
it has never been fabricated.

**This is not the independent review the board still needs.** It was done by
the same party that drew the board, so it catches careless errors, not
misconceptions. Someone who works with power electronics should look at it
before anyone orders a panel. What follows is what was checked, what held up,
and what did not.

## What has to change, or be confirmed, before ordering

| # | Severity | Finding | Status |
| --- | --- | --- | --- |
| 1 | High | A short-circuit failure of Q3 defeats every layer of the pump cutoff | Open, needs a decision |
| 2 | High | The demand input has no clamp, and the flight controller's signal level is unconfirmed | **Fixed**: D9 added |
| 3 | Medium | The fuse's DC rating and interrupting capacity are unverified | Open, datasheet unreachable |
| 4 | Medium | The pump-live sense has little margin and optocouplers fade with age | **Fixed**: R13 is now 47 kΩ |
| 5 | Low | Gate drive is 7.8 V against a threshold that can be 5.0 V | Open, measure on the bench |
| 6 | Low | The inrush claim rests on an unrecorded assumption | Open, catch it on a scope |
| 7 | Low | The red LED says "pump live" but means "pump commanded" | Open, needs a decision |

### 1. A shorted Q3 cannot be switched off (High)

Every layer of the cutoff - the flight controller script, the alternating
permit, the board's charge pump, the processor's own enable, the photovoltaic
driver - acts on **Q3's gate**. If Q3 fails short, which is how power MOSFETs
usually fail, the pump runs and nothing on the board can stop it. The 4 A fuse
will not clear at the pump's 1.2 A working current, so the pump keeps running
until the battery is physically disconnected.

The board can *see* this: the optocoupler on PUMP_P reports pump voltage back
to the processor, and the firmware already raises `GUARD_SWITCH_STUCK` when the
pump is powered while it should not be. It just cannot act on it.

The README's cutoff table says "Any one of them stops it", which is true of the
control chain and not true of the switch itself. Either:

* add a second series element that fails differently - a mechanical relay in
  the pump feed is the obvious one, at a cost in mass and another thing to go
  wrong; or
* accept it, say so plainly in the build guide and the pilot's procedure, and
  make the drill explicit: a stuck pump means land now and disconnect the
  battery before approaching the boom.

Whichever is chosen, the claim in the README needs correcting.

### 2. The demand input has no clamp (High) - fixed, D9 added

The flight controller's PWM output arrives at J1 pin 4 and reaches the
processor through R3 (1 kΩ) with R4 (100 kΩ) to ground. That is a series
resistor, not a divider: the processor pin sees essentially the full signal.

* At 3.3 V logic the pin sees 3.27 V, which is correct and clean.
* At 5 V logic nothing holds it down. The pin is driven above the ESP32's
  3.6 V absolute maximum until the module's own protection diode starts to
  conduct, and that diode then has to pass about a milliamp for as long as
  the signal is high. It is not rated to do that, and the pin, or the module,
  would be damaged.

Nobody has confirmed which level the attachment port delivers - that is still
[question 3 for Arrow](questions-for-arrow.md) - so the board was changed to
work either way.

**The fix.** D9, a Vishay BAT54W Schottky diode in SOD-123, now runs from
PWM_IN to the 3.3 V rail: anode on the signal, cathode on the rail. It sits
next to R3 and R4 on the board, with the rail brought down the left edge on
the back face.

| Signal at J1 pin 4 | What the processor pin sees | Current through D9 |
| --- | --- | --- |
| 3.3 V logic | 3.27 V, exactly as before | none, D9 is reverse-biased |
| 5 V logic | about 3.63 V | about 1.4 mA while the pulse is high |

The 3.63 V comes from Vishay's **maximum** forward drop, 0.32 V at 1 mA; a
typical part sits lower. That is still a whisker over the module's 3.6 V
absolute maximum, and saying it holds the pin inside its rating would be
wrong. What the diode does buy is the thing that rating exists to protect:
the module's internal protection diode is silicon and needs roughly 0.6 V to
conduct, so with a Schottky holding the pin 0.33 V above the rail that diode
stays off and essentially no current enters the die. The clamp current flows
into the 3.3 V rail instead, where the processor's own draw, tens of times
larger, absorbs it.

Two side effects, both checked and both small. D9's reverse leakage is at most
2 µA, which through R4 lifts a disconnected input by 0.2 V - and the firmware
decodes pulse edges, not levels, so a steady input reads as no demand whatever
its voltage. Its 10 pF against R3 gives a 10 ns time constant on a signal
whose pulses are a millisecond long.

Measure the pin voltage on the bench before trusting any of this
([sheet 3, step 3](../docs/Operations/Spray-Unit-Test-Sheets.md#sheet-3-board-bring-up)).

### 3. The fuse's DC rating is unverified (Medium)

F1 is a Littelfuse 0154004.DR, a 4 A Nano2 surface-mount fuse, in the positive
battery line ahead of the TVS. The placement is right. What is missing is
evidence that this fuse can **interrupt 61 V DC**: a fully charged 14S pack
holds an arc far better than mains AC, which crosses zero a hundred times a
second. Many small surface-mount fuses carry an AC rating and a much lower DC
one, or a low breaking current.

The datasheet could not be reached from here (three mirrors refused or timed
out). Before ordering, read the 154 series datasheet and confirm the DC voltage
rating and the DC interrupting rating at 60 V or more. If it falls short, this
is not a small change: it needs a fuse rated for the pack.

### 4. The pump-live sense runs on thin margin (Medium) - fixed, R13 is 47 kΩ

U5 (LTV-817S) senses pump voltage through R16 and R17, 15 kΩ each. Over the
pump's 44 to 61 V range that is 1.4 to 2.0 mA through the LED, with the worst
case at the bottom. Its collector has to pull the PUMP_LIVE_N pull-up down far
enough for the processor to read a low, which it needs to reach about 0.8 V.

Lite-On rate the ungraded LTV-817 at a minimum of 50 % **at 5 mA**, and the
ratio falls below the test current. Optocoupler LEDs dim with age and heat,
commonly by a fifth to a half over years of service. This sense is what tells
the firmware that the pump switch obeyed, so it going quietly unreliable is the
wrong kind of failure.

**The fix.** R13 is now 47 kΩ instead of 10 kΩ. The transfer ratio the part has
to keep falls with it:

| Pull-up | Current the optocoupler must sink | Transfer ratio it needs at 1.4 mA |
| --- | --- | --- |
| 10 kΩ, as reviewed | 300 µA | 21 % |
| 47 kΩ, as the board now stands | 64 µA | 4.5 % |

The part's rated floor is 50 % at 5 mA; at 1.4 mA it will be lower, and this
review could not pin down by how much. Needing 4.5 % instead of 21 % multiplies
whatever margin there is by 4.7, which is the point: the fix does not depend on
knowing the number. The cost is a slower rising edge: 47 kΩ into roughly 30 pF of collector, track and pin is a 1.4 µs time
constant, against firmware that samples this line every 20 ms.

The other way to fix it, ordering a ranked LTV-817C (200-400 %) instead of the
unranked part, was not taken: it would have left a 10 kΩ pull-up depending on a
tighter part being in stock, where the resistor change costs nothing and depends
on nothing.

### 5. Gate drive against threshold (Low)

U4 (VOM1271) gives 7.8 V minimum at the 10 mA the LED circuit provides
(measured against its datasheet: 7.8 V minimum, 8.4 V typical at 10 mA).
Q3's gate threshold can be as high as 5.0 V, and its on-resistance is only
specified at 10 V of gate drive. The switch will work - at 2.5 A even a
doubled on-resistance is under half a watt - but it is not generously driven.

Measure the drop across Q3 at full pump current during the bench tests
([sheet 3, step 9](../docs/Operations/Spray-Unit-Test-Sheets.md#sheet-3-board-bring-up)).
Above about 0.3 V at 2.5 A, a logic-level MOSFET of the same package would be
the better part.

### 6. The inrush figure rests on an assumption nobody wrote down (Low)

The README says C13 slows turn-on to about 30 ms and holds inrush to about 3 A.
That number came from a simulation whose assumed pump input capacitance is not
recorded anywhere, and the pump's capacitance has never been measured. The
shape of the claim is right - the photovoltaic driver sources only 6 to 15 µA,
so charging 10 nF genuinely takes milliseconds - but the current figure is not
evidence. Either record the assumed capacitance beside the claim, or mark it
provisional until the turn-on is caught on a scope.

### 7. The red LED means something other than its label (Low)

D5 is silkscreened "PUMP LIVE" but sits in the driver's LED return path, so it
shows that the board is *commanding* the pump on. In the one failure where the
difference matters - Q3 shorted - the pump is live and the LED is dark, which
is exactly backwards for someone deciding whether the boom is safe to touch.
Drive it from the optocoupler side, which does see real pump voltage, or
relabel it "PUMP DRIVE".

## What was checked and held up

| Check | Result |
| --- | --- |
| Firmware pin map against the schematic | All nine signals match, including both CAN pins |
| Isolator wiring (TI ISO7710, SOIC-8) | Correct: pin 1 and pin 3 are both VCC1 and both are tied to 3.3 V, pin 7 is a no-connect, IN and OUT the right way round |
| What the isolator does when the processor dies | The part is the F suffix, whose output defaults **low** when its input side loses power, so a dead processor cannot command flow. Verified in the datasheet, not assumed. |
| Design rule check, rerun here | 0 errors, 0 unconnected, 0 differences between schematic and board, 4 silkscreen warnings. Rerun after the two fixes with the same result. |
| Isolation between aircraft and pump sides | The 0.6 mm rule covers all ten pump-side nets; no net is left in the default class |
| Spacing at the real voltages | Every 53 V net keeps 0.6 mm or more to everything. Ten places are closer, down to 0.26 mm: eight between the isolated 3.3 V signals and the pump return, where only 3.3 V stands across them, and two between that return and the gate network's RC node, which a 1 kΩ resistor holds at return potential and which only swings during switching. Neither is a concern at these voltages. |
| Current paths | Poured copper on both faces for the battery, pump and return nets, with 1.5 mm tracks; the 0.3 mm tracks on HV_RTN are signal stubs, not the return path |
| Decoupling placement | 3.4 to 4.3 mm pad to pad on every supply pin that needs it |
| Protection placement | The pump TVS sits 4.8 mm from the pump connector, the fuse 7.9 mm from the battery connector, both on the right side of what they protect |
| TVS choice against the pack | SMBJ64A stands off 64 V against a 60.9 V full pack, and clamps near 103 V, below Q3's 150 V rating. This answers one of the README's own open questions. |
| Reverse battery | A reversed pack forward-biases the TVS and blows the fuse, which is the intended behaviour |
| Flow meter input level | The 2.2k, 10k, 20k chain gives 3.1 V for a high, above the processor's 2.48 V threshold, and no more than 3.33 V even if the sensor drives hard. Correct for either sensor output type. |
| Tank level input | Pull-up to 3.3 V with a series resistor, nothing above 3.3 V reaches the pin |
| Isolated supply preload | R14 loads the unregulated converter so its output cannot drift high at no load |
| Gate clamp | The 15 V Zener keeps gate-source inside the ±20 V rating |

## Smaller notes, no action needed before ordering

* There is no footprint for a CAN termination resistor. Correct for a node in
  the middle of a bus, awkward if this board ever ends up at the end of one.
* GPIO0 relies on the module's internal pull-up for normal boot. That is how
  the Espressif reference design does it, but an external 10 kΩ costs nothing and
  removes a long programming cable as a source of mystery.
* The 100 V capacitor on the battery input loses roughly half its value at
  61 V of bias, as all ceramics do. It is there for local decoupling, so this
  does not matter, but do not count on 2.2 µF.
* Refilling the copper pours for the two fixes also brought them in line with
  the board's own edge rule, which they had drifted out of: filled copper now
  stops 0.5 mm from the outline instead of 0.4 mm. Every gerber changes
  slightly at the border because of it.

## Sources

Figures above were read from: the Vishay VOM1271 datasheet (document 83469),
the Vishay BAT54W datasheet (document 86408, SOD-123), the Texas Instruments
ISO7710 datasheet (SLLSER9E, revised December 2024), the Infineon IRFR4615PbF
datasheet, and Lite-On's published transfer-ratio ranks for the LTV-817 family.
The Littelfuse 154 series datasheet could not be reached, which is why finding
3 is open rather than answered.
