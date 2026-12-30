"""Open Agri Drone (OAD) - design, planning, spray control, simulation and analysis.

Modules
-------
config      load the single-source-of-truth design file (config/oad_h6.yaml)
sizing      multirotor sizing: mass budget, CG, inertia, hover power, endurance,
            arm structure, ArduPilot starting parameters
spray       application-rate maths, nozzle/pump models, calibration fitting,
            ArduPilot AC_Sprayer control law
coverage    boustrophedon coverage planning with spray sections and no-spray zones
mission     ArduPilot/QGC mission files (QGC WPL 110) and geofences
deposition  spray deposition grid and application-quality metrics
simulate    fast offline simulator (vehicle + pump + controller + deposition)
estimation  teaching Kalman filters (GNSS/IMU fusion) used in docs/06
control     teaching PID / cascaded controllers used in docs/07
sitl_model  generate the ArduPilot SITL JSON frame model from the sizing
sitl        drive ArduPilot SITL through a complete spray mission (pymavlink)
logs        telemetry/log analysis -> as-applied map and tracking metrics
geo         local ENU <-> WGS-84 conversions
"""

__version__ = "0.1.0"
