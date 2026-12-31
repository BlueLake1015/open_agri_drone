# Two decisions before the spray control board is ordered

For whoever reviews the board. Everything else the
[first review](spray-board-review.md) turned up has either been fixed or is a
bench measurement waiting for hardware. These two are not ours to settle by
arithmetic: both are judgements about how much risk is acceptable, and both
cost something real if the answer is "not this much".

The board is `src/pcb/spray_pcb`, revision A, never fabricated. It switches
battery power to a 5 litre crop sprayer hanging under a 25 kg quadcopter. The
pack is 14S LiHV: 60.9 V fully charged, 44 V empty.

**Written by the same person who drew the board.** Check the arithmetic rather
than taking it. Where a number came from a datasheet, a distributor or an
assumption, it says so.

---

## Decision 1. Is a 50 A breaking capacity enough on this branch?

### What is true

F1 on this board is a Littelfuse 0154004.DR, a 4 A Nano2 in a holder, in the
positive battery line. Its ratings, from Littelfuse's product pages and three
distributor listings which all agree: **125 V AC/DC, breaking capacity 50 A**.
The voltage is fine. The breaking capacity is the question.

A fuse asked to interrupt more current than it is rated for does not simply
fail to clear. It can rupture, and the arc can continue through what is left of
it. So the number to compare against is the current the source can actually
deliver into a bolted fault:

| Wiring between pack and fault | Loop resistance | Prospective current |
| --- | --- | --- |
| Short leads, two XT30 pairs | 22 mΩ | 2,800 A |
| A metre of thin wire | 42 mΩ | 1,450 A |
| Deliberately pessimistic | 112 mΩ | 540 A |

That uses 60.9 V and a pack internal resistance of **12 mΩ, which is an
estimate, not a measurement** — it is marked `MEASURE` in `agri/config/quiver.yaml`.
The real figure moves the numbers but not the conclusion: even the pessimistic
row is ten times the rating.

No fuse in this footprint closes the gap. Surface-mount fuses of this size top
out around 50 to 300 A; reaching thousands means a sand-filled ceramic
cartridge and a holder.

### The part that makes this interesting

**Arrow fuse the same branch the same way.** On the aircraft's main board, F2
is a 0154005.DR — same 154 series, 5 A, same 50 A breaking capacity — sitting
between the HV+ bus and J26, the belly port tap this unit feeds from. The
battery board has no main pack fuse; its fuses are small auxiliary ones and the
path to the motors is unfused, which is ordinary for an aircraft like this.

So the pump branch already carries a fuse at its source, our F1 is the second
one in the same wire, and whatever is wrong with ours is equally wrong with
theirs. That turns this from a defect in one payload board into a question
about how the platform protects its auxiliary branches.

### What we would like you to decide

1. Is 50 A of breaking capacity defensible on a branch fed from this pack? If
   you think it is — because the prospective current at the fuse is lower than
   the table suggests, or because the failure mode of an over-duty fuse in this
   geometry is acceptable — say so and we will stop worrying about it.
2. If it is not, does the fix belong on this board, in the harness, or on the
   aircraft? Our instinct is that it belongs at the battery tap and is
   therefore Arrow's to answer, not ours to patch downstream.
3. Separately: F1 at 4 A and F2 at 5 A are the same family and **will not
   discriminate**. A fault on this board is about as likely to take out the
   main board's fuse as ours, and that one needs the aircraft opened up. Is
   that worth designing around, or is it noise next to everything else?

### What we have done meanwhile

F1 stays. Against a stalled pump or a partial fault drawing five or ten amps it
works correctly and inside its rating, and that is worth having. The build
guide and the parts list now describe it as overload protection and not
short-circuit protection, which is what it is.

### What would change the answer

The pack's measured internal resistance, and whether the Tattu 4.0 pack has
protection of its own between the cells and the connector. Neither is known
here. The first is a bench measurement; the second is a question for Grepow or
Arrow.

---

## Decision 2. Accept that a shorted switch cannot be stopped?

### What is true

Q3, an IRFR4615, is the only thing in series with the pump. Every layer of the
cutoff acts on its gate:

| Layer | What it does |
| --- | --- |
| Flight controller script | Stops spraying on radio loss, mode change, low battery, low tank, too high |
| Alternating permit | A steady level cannot pass C7, so a stuck signal cannot hold Q1 on |
| Processor enable | Q2 is in series with Q1; both must conduct |
| Photovoltaic driver | U4 is the only supply for Q3's gate |

All five act on one gate. Power MOSFETs usually fail short, drain to source.
If Q3 does, the pump runs and **nothing on the board can stop it**. F1 will not
clear at the pump's 1.2 A working current.

Two things bound the consequence, and they matter to the judgement:

* **It is detected and now indicated.** U5's optocoupler reports pump voltage
  back to the processor, the firmware raises `GUARD_SWITCH_STUCK`, and since
  the last revision the red board LED is driven from that same optocoupler, so
  it is lit whenever the pump has power on it — including when the board is
  commanding it off.
* **The tank bounds it.** A stuck pump settles at 1.28 L/min where the pump
  curve meets the nozzle and check-valve curve, which empties the 5 litre tank
  in **3.9 minutes**. That is barely faster than spraying normally (1.18 L/min,
  4.3 minutes). The failure is an uncommanded 4 minutes of spray, not an
  unbounded discharge.

So the hazard is: up to five litres of product goes where it was not meant to,
and the boom is live while someone decides whether to approach it. The written
drill is to land, disconnect the battery, and only then go near the boom.

### The options, with what they actually cost

**(a) Accept it, document it, keep the drill.** Costs nothing. This is the
current state: the review says it, the build guide says it, the LED shows it.

**(b) Second MOSFET in series, independently driven.** Q3 is a high-side
switch, so a second one needs its own floating gate drive: about five parts —
MOSFET, photovoltaic driver, LED resistor, gate RC, Zener — plus board area.
Be clear about what it buys: it does **not** fail differently, it makes two
independent failures necessary instead of one. It also adds a new way to lose
the pump in flight for no good reason.

**(c) A relay in series.** We looked; this one is closed. Small PCB relays are
rated **30 V DC**: the Panasonic PA-N series and the Omron G5NB-EL and G6DN all
give 5 A at 250 V AC and 5 A at 30 V DC. Breaking 60 V DC takes a contactor,
which is 100 g or more against a take-off margin of 0.6 kg. This is the same
physics as decision 1 — direct current at 60 V does not want to stop arcing.

**(d) A normally-closed valve in the liquid line.** The only option that really
does fail differently, because it is not electrical. Costs mass, a second thing
to power, another joint to leak, and pressure drop the pump cannot spare — it
has 0.36 bar in hand, and that is before the check-valve spring question in the
parts list.

### What we would like you to decide

1. Given the consequence is bounded at roughly four minutes and five litres,
   detected, and indicated — is (a) enough?
2. If not, is (b) worth five parts for "two failures instead of one", or does
   only (d) count as a real second layer?
3. Does your answer change if this stops being a one-off? Our own view is that
   (a) is defensible for an aircraft its builder flies and understands, and
   that something more is needed before anyone else flies one. We would like to
   know if you think that line is in the right place.

### What would change the answer

The probability of Q3 failing short, which nobody here can put a number on,
because the two things that would stress it are both unmeasured: the turn-on
inrush (finding 6 — the "3 A in 30 ms" figure rests on an assumed pump
capacitance nobody recorded) and the gate drive margin (finding 5 — 7.8 V
minimum against a threshold that can be 5.0 V). Both are bench measurements on
[sheet 3](../docs/Operations/Spray-Unit-Test-Sheets.md#sheet-3-board-bring-up).
If either comes back poor, decision 2 should be revisited with real numbers
rather than this one.

---

## What is not being asked here

Everything else from the review is either done or waiting on hardware:

| Finding | State |
| --- | --- |
| 2, demand input had no clamp | Fixed, D9 added |
| 4, pump-live sense margin | Fixed, R13 is 47 kΩ |
| 7, red LED meant the wrong thing | Fixed, Q4 buffers the optocoupler |
| 5, gate drive against threshold | Bench measurement, sheet 3 |
| 6, inrush claim | Catch the turn-on on a scope |
| Heat with the lid closed | Answered: about 1.1 W, a 4 to 6 K rise |

The board also still wants the ordinary review these two questions are not —
layout, isolation, part choice — and that is the more valuable half of your
time.
