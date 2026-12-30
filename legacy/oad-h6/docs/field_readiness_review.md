# Which open agricultural drone is ready for farm use?

**Decision as of 21 December 2026.** Follow Arrow's Project Caribou for open
aircraft engineering. Defer a production build. No project reviewed met both
the requirement for a reproducible open design and the requirement for
demonstrated routine crop treatment on that same design. For work due this
season, compare qualified local operators with experience on the relevant crop.

## Why the version matters

Arrow publishes more evidence of engineering work than the agricultural
prototypes reviewed here. Its [project description](https://github.com/Arrow-air/project-caribou)
identifies a heavy aircraft in a different size class from OAD-H6. The
repository includes mechanical models, KiCad designs, manufacturing data and
battery-board firmware under CERN-OHL-S-2.0. ArduPilot provides the separate
flight software. I could not verify a reproducible design for every purchased
component or a complete flight computer designed by Arrow.

| Question | Finding and source |
| --- | --- |
| Is the project maintained? | Yes. A [December 18 change](https://github.com/Arrow-air/project-caribou/commit/b6e106df627c4f7f0798ee71f80d663d86d1c430) added automatic geometry checks to pull requests. |
| Has an aircraft flown? | Arrow's [October progress report](https://dao.arrowair.com/t/project-caribou-october-2026-progress-report/195) describes untethered PT1 flight. This is a developer report about the first prototype. |
| Can that evidence carry over to the active design? | The [version history](https://github.com/Arrow-air/project-caribou/blob/eb6e4db5e51c2e11f15a8ca5fe6d41d85e51f37a/VERSIONS.md) distinguishes three iterations. PT1.5 changed the airframe. PT2 changes the frame, electronics and machined parts. PT1 and PT1.5 remain unfrozen. |
| Is the current design published in full? | At [revision eb6e4db](https://github.com/Arrow-air/project-caribou/tree/eb6e4db5e51c2e11f15a8ca5fe6d41d85e51f37a/pt2), PT2 contained four Markdown files and seven empty directory markers. The [release page](https://github.com/Arrow-air/project-caribou/releases) had no packaged releases. The [December meeting notes](https://github.com/Arrow-air/project-caribou/wiki/2026%E2%80%9012) describe ongoing design decisions. |
| Does it have agricultural performance evidence? | I found no same-version report of repeat crop trials, crop outcomes, off-target effects, operating costs and downtime. An aircraft flight test answers a narrower question. |

## Other candidates

| Project | Strongest evidence | Reason to exclude from a production build |
| --- | --- | --- |
| IvLabs dual UAV | The [authors](https://github.com/IvLabs/Dual_UAV_Scan-and-Spray_for_Precision_Agriculture) report a two-acre experiment. The scan aircraft has a telemetry file. | The published performance figures concern detection and positioning. No complete aircraft fabrication set or repository-wide license was evident. A scan log cannot establish crop outcomes. |
| Arrow Quiver | The [November report](https://dao.arrowair.com/t/project-quiver-november-2026-progress-report/197) documents 23 flights by the Houston unit, a crash and repairs. | Substantial aircraft test experience, with no matching evidence of repeat crop-treatment trials found. |
| DP-Agrispray and Coding-yeager Agrispray | Both have 19 STEP files in the reviewed snapshots. [Earlier file review](01_foundation.md) describes the design. | The electrical folders contain images. The later October 2026 change to Coding-yeager's project only edited the README. No verified current field release. |
| NathanBuildsDIY dronev2 | FreeCAD macros, meshes, parts information and host software. | The latest change found was in August 2025. No clear project-wide license found. |
| ClayBuilds HexDrone | [Mechanical design and flight observations](https://github.com/ClayBuilds/HexDrone) including an account of a loss of control. | Purchased flight controller. No evidence found for the agricultural application. |
| Vuela Open Science Drone Toolkit | [Peer-reviewed publication](https://doi.org/10.1371/journal.pone.0284184) and an assembly guide. | A good example of documenting agricultural imaging. Its validation concerns data collection. |
| CollinWorth, prashantmeni, Reign-chek and dhprlabs | Repository snapshots show software or descriptive material. | No complete set of mechanical and electrical design sources found in the default branches. |

## What would justify changing the decision?

1. A fixed revision with clear reuse terms, an itemised parts list, mechanical
   and electrical sources, compatible software versions and assembly records.
   An independent build should identify deviations from that revision.
2. Replicated field evidence for that same aircraft and the intended crop,
   including a comparison with existing practice, adverse events and off-target
   effects. The [University of Kentucky study](https://news.mgcafe.uky.edu/article/using-drones-protect-kentucky-corn-uk-researchers-lead-precision-agriculture-study)
   illustrates why outcomes and context matter. Its preliminary comparisons
   occurred under low disease pressure. It did not test any aircraft in this review.
3. Documented cost per treated hectare including labour and downtime, available
   maintenance and parts, and an operator qualified for the local jurisdiction.
   [Iowa State Extension](https://crops.extension.iastate.edu/post/planning-spray-drone-adoption)
   discusses the ownership and contractor decision. Its regulatory guidance is
   jurisdiction-specific.

## Scope and limits

The search covered English, Spanish, Portuguese and Chinese results across
GitHub, hardware archives, project forums, university publications and field
studies. I reviewed public repository metadata and file inventories, sampled
design documents and compared dates against actual changes. GitHub rate-limited
some broad searches. Direct checks of the shortlisted projects succeeded.
This was a public evidence review, with no physical inspection, independent
flight testing or legal determination. Missing public evidence does not
establish that a private test never occurred.
