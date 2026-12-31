# Spray control board

**Revision A, design draft. Never built or tested. Get it reviewed before ordering.**

![Board layout](../../../docs/images/spray-board.png)

Switches battery power to the spray pump, measures flow and reports the tank to
the autopilot. The [build guide](../../../docs/Manufacturing/Spray-Unit.md) covers
wiring and tests. The firmware is in [agri](../../../agri/README.md).

| Block | How it works |
| --- | --- |
| Hardware cutoff | C7, D4, C8 and R9 turn an alternating 12VSW into a gate voltage for Q1. A steady level cannot pass C7, so it cannot keep Q1 on. |
| Processor enable | Q2 is in series with Q1. Both must conduct to light the driver U4. |
| Pump switch | U4 drives Q3 with no other supply. C13 slows the turn-on to about 30 ms, which limits the inrush to about 3 A in simulation. |
| Isolation | U4, U5, U6 and PS2 are the only parts that bridge the aircraft side and the pump side. |
| Controller | ESP32-WROOM-32UE. It has no antenna and the firmware never starts the radio. |
| Demand input | R3 feeds the processor through 1 kΩ with R4 to ground, and D9 clamps the pin to the 3.3 V rail. A 5 V flight controller output cannot reach the die. |
| Red light | Q4 lights D5 from PUMP_LIVE_N, the optocoupler that watches the pump itself, so the light means what the silkscreen says. |

KiCad 9 results: no electrical rule errors, no unrouted connections, no
differences between schematic and board. Four silkscreen warnings remain.

**Reviewed once, by the same hands that drew it**, so it still needs an
independent eye: [findings](../../../verification/spray-board-review.md). D6's
clamp voltage against Q3's rating and the 0.6 mm isolation gap came out fine.
Three findings were fixed in this draft: D9 now clamps the demand input, R13
rose from 10 kΩ to 47 kΩ so the pump-live optocoupler keeps working as it ages,
and the red light now follows the pump instead of the command that asked for it.
Still open, and written up for a reviewer in
[two decisions](../../../verification/spray-board-decisions.md): what happens
if Q3 fails short, and whether 50 A of fuse breaking capacity is enough on a
branch fed from this pack. Heat with the lid closed is
no longer open - the board makes about 1.1 W, which lifts the box 4 to 6 K.

`production/` holds draft Gerbers, positions and the parts list.
