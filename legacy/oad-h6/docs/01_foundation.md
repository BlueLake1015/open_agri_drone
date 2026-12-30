# 1 · Choosing a robotics foundation

**Keep ArduPilot as the single autopilot for the simulation study.** The
repository already has a MAVLink recorder and a saved run. ArduPilot lets
a learner trace a position measurement from a sensor model through a real
estimator into a log. The reviewed hardware projects leave gaps in maintenance,
reproduction or reuse permissions. No candidate below established a maintained,
fully documented and independently validated OAD-H6 build.

## Recheck the decision

Evidence reviewed 20 December 2026. A dated software change carries more
weight here than a star count, an updated README or a recent merge alone.

1. **Check the release.** The local simulator's version files identify
   ArduCopter 4.7.3, revision `d9c5097c`. Its
   [14 November release notes](https://github.com/ArduPilot/ardupilot/blob/d9c5097c3d8333435712ffed86bca8ce00c4bb46/ArduCopter/ReleaseNotes.txt)
   describe changes to gyro logging and fixes to position hold and vibration
   compensation. The [October stable release](https://discuss.ardupilot.org/t/copter-4-7-2-released/145800)
   provides another maintenance signal. The downloaded binary is ignored by
   Git. The archived CSV alone does not establish its exact producing build.
2. **Check the implementation.** Read
   [the SITL architecture](https://ardupilot.org/dev/docs/sitl-simulator-software-in-the-loop.html)
   and then follow `SelectVelPosFusion` and `FuseVelPosNED` in
   [the pinned source revision](https://github.com/ArduPilot/ardupilot/blob/d9c5097c3d8333435712ffed86bca8ce00c4bb46/libraries/AP_NavEKF3/AP_NavEKF3_PosVelFusion.cpp#L497).
   The [upstream license file](https://github.com/ArduPilot/ardupilot/blob/d9c5097c3d8333435712ffed86bca8ce00c4bb46/COPYING.txt)
   contains GPLv3. This repository implements the small teaching filter independently.
3. **Check field evidence separately.** The external
   [ArduLogs archive](https://zenodo.org/records/11525490) describes 1,104 flight
   instances from ArduPilot-based vehicles. That is evidence of use of the
   platform. It does not validate this design, a particular release or any
   application accuracy. No external logs were imported into the lab.

## What the alternatives actually include

Snapshot links below identify the files inspected. A missing top-level license
is a reason to clarify reuse terms before copying material. No candidate CAD,
code or telemetry was copied into the lessons.

| Candidate | Files and evidence | Decision |
| --- | --- | --- |
| [DP-Agrispray](https://github.com/ayush18-pixel/DP-Agrispray/tree/1d1b2c6f5633697af775eac806495414439f117d) | November 2025 snapshot includes a STEP assembly and parts, electrical images, embedded code and a CC BY-SA 4.0 license file. | Closest integrated reference. The inspected revision was a README change. Recent substantive maintenance and a repeatable physical validation record remained unverified. |
| [dronev2](https://github.com/NathanBuildsDIY/dronev2/tree/6ce76fef390fcf621c7a633eaaf6c40bec13a22e) | August 2025 snapshot includes FreeCAD macros, meshes, a schematic and parts PDF, and host scripts. | Useful mechanical documentation. No top-level license or recent maintenance established in the snapshot. |
| [IvLabs](https://github.com/IvLabs/Dual_UAV_Scan-and-Spray_for_Precision_Agriculture/tree/1a60e855edfde577e7d3ad863f32d5fee21fb9f0) | October 2026 merge. The authors report a two-acre experiment. The scan log parsed to 2,855 global position records and 3,837 heartbeats. | The log establishes telemetry exists. It cannot independently verify the reported field performance. No top-level license or complete fabrication package found. |
| [Adaptive Dual Nozzle](https://github.com/HarshalKolhe02/Adaptive-Dual-Nozzle-Sprayer/tree/2b07faca5bb29cce728c44c5bd68efc76bcb6a56) | January 2026 README change. Circuit and PCB PDFs, diagrams and Python scripts. | A subsystem reference with no complete vehicle design or top-level license in the snapshot. |
| [PX4](https://github.com/PX4/PX4-Autopilot) and [Pixhawk Standards](https://github.com/pixhawk/Pixhawk-Standards) | An alternative autopilot and a collection of hardware specifications, respectively. | A second autopilot would need a separate integration and validation effort. Interface standards alone do not supply a tested airframe. |

The optional CAD tool is [CadQuery 2.8.0](https://github.com/CadQuery/cadquery/releases/tag/v2.8.0).
Its [change log](https://github.com/CadQuery/cadquery/blob/v2.8.0/changes.md)
includes work on STEP units and the geometry kernel. Its
[license](https://github.com/CadQuery/cadquery/blob/v2.8.0/LICENSE) is Apache 2.0.
The fixture is designed here. The screws, contacts, resistors and meter are
ordinary purchased parts, listed in [the bench lesson](02_bench.md).

**Exercise.** Classify each piece of evidence as a design input, software
test or physical measurement. A mass entered in YAML is an input. An imported
STEP volume is a software check. A measured part mass with instrument,
units and uncertainty would be physical evidence.
