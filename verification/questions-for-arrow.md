# Questions for Arrow

Four things only Arrow can answer. Three can change hardware we would otherwise
order; the third now only tells us how hard one diode works. Post them as
issues on
[Arrow-air/project-quiver](https://github.com/Arrow-air/project-quiver/issues)
or ask directly. Record the answers here and update the file they affect.

The last column names what has to change if the answer is not what we assumed.

| # | Question | We currently assume | If the answer differs |
| --- | --- | --- | --- |
| 1 | What load can the bottom attachment port carry, in flight and on landing? | That it will hold 7.2 kg, with two safety tethers as backup | The whole spray unit mount. A lower rating means a smaller tank. |
| 2 | Which connector does the Tattu 4.0 14S 20 Ah pack need on the battery board, Molex or ACES? | Unknown; the CAD still shows the 30 Ah pack | A connector to buy, and the battery board build |
| 3 | What voltage do the FMU PWM outputs reach at the attachment port, 3.3 V or 5 V? | 3.3 V | Nothing now. The spray board's demand input gained a clamp diode (D9) that makes it safe either way; a 5 V answer only means D9 carries about 1.4 mA on every pulse. Still worth knowing. |
| 4 | Main board R8: the schematic says 100 kΩ, the part code says 10 kΩ. Which is fitted? | Unknown | Nothing of ours, but it affects anyone building the main board |

## Suggested wording

> **1. Bottom attachment port load rating**
>
> We are building a 5 litre sprayer that hangs from the bottom port. Full, it
> weighs 7.2 kg. The interface document (version 1.0 draft) does not give a
> load rating for the port or the quick release.
>
> What static and dynamic load is the bottom port rated for, including a hard
> landing? Is there a test you have already run that we could repeat?

> **2. Battery connector on the 20 Ah pack**
>
> We are using the Tattu 4.0 14S 20 Ah pack instead of the 30 Ah, for payload.
> Grepow sell it with either a Molex or an ACES plug. Which one mates with the
> battery board as built, and is there a cable in the harness set for it?

> **3. FMU PWM signal level at the attachment port**
>
> Our payload reads one of the flight controller's PWM outputs through the
> bottom port. We have protected our input for either level, but we would
> still like to know whether that line arrives at 3.3 V or 5 V logic, after
> whatever buffering the main and attachment boards do.

> **4. Main board R8**
>
> In the main board schematic R8 is drawn as 100 kΩ, but the part code in the
> BOM is a 10 kΩ. Which value is fitted on the boards you have built?

## Answers

Record them here with the date, then update the files named above and remove
the matching rows from [known issues](README.md).

| # | Date | Answer | What we changed |
| --- | --- | --- | --- |
| 1 | | | |
| 2 | | | |
| 3 | | | |
| 4 | | | |
