"""Open Agri Drone: planning, spray control, simulation and log analysis.

Modules
-------
config      load the design file (config/quiver.yaml), the single source of truth
aircraft    mass, centre of gravity, inertia, power and endurance of the Quiver
            carrying the spray unit, fitted to Arrow's measured flights
spray       application-rate maths, nozzle and pump models, calibration fitting,
            ArduPilot AC_Sprayer control law
control     closed-loop spray rate controller (the Python twin of the board firmware)
coverage    boustrophedon coverage planning with spray sections and no-spray zones
mission     ArduPilot/QGC mission files (QGC WPL 110) and geofences
deposition  spray deposition grid and application-quality metrics
simulate    fast offline simulator (vehicle + pump + controller + deposition)
sitl_model  ArduPilot SITL frame model and simulator-only parameters
sitl        drive ArduPilot SITL through a complete spray mission (pymavlink)
logs        telemetry and log analysis: as-applied map and tracking metrics
geo         local ENU to WGS-84 conversions
"""

__version__ = "0.1.0"
