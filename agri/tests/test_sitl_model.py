"""The simulated aircraft, and the parameters that connect it to the real one.

Two things can go wrong quietly here. The committed model files can fall
behind the design, so the simulation stops describing the aircraft. And the
simulator-only parameter file can drift from the real spray parameters, so a
failure is tested at a threshold the aircraft does not use.
"""
import json

import pytest

from oad.aircraft import flight_point, full_and_empty
from oad.config import REPO_ROOT, load_design
from oad.sitl_model import (ARROW_PARAMS, HEADER, SPRAY_PARAMS, TANK_SCRIPT, arrow_tuning,
                            frame_model, read_param_file, sitl_params, spray_overlay,
                            write_frame_model, write_params)

MODEL_JSON = REPO_ROOT / "firmware/ardupilot/sitl/quiver_spray.json"
SITL_PARM = REPO_ROOT / "firmware/ardupilot/sitl/quiver_spray_sitl.parm"


@pytest.fixture(scope="module")
def design():
    return load_design()


# ------------------------------------------------------------- frame model
def test_frame_model_is_this_aircraft(design):
    m = frame_model(design)
    full, _ = full_and_empty(design)
    assert m["mass"] == pytest.approx(full["mass"], abs=0.01)
    assert m["num_motors"] == 4
    assert len(m["moment_inertia"]) == 3
    assert m["battCapacityAh"] == design["propulsion"]["battery_capacity_ah"]


def test_hover_setting_leaves_a_thrust_margin(design):
    """hoverThrOut is the fraction of maximum thrust used to hover, so one over
    it is the thrust margin the simulated aircraft has. Below about 1.5 it
    could not climb away or hold height on three motors."""
    m = frame_model(design)
    assert 0.25 < m["hoverThrOut"] < 0.67
    assert 1 / m["hoverThrOut"] > 1.5


def test_reference_power_is_the_measured_hover_power(design):
    """SIM_Frame reads refCurrent * refVoltage as the power needed to hover.
    Feeding it the cruise power instead makes the simulated battery last longer
    than the real one."""
    m = frame_model(design)
    full, _ = full_and_empty(design)
    expected = flight_point(design, full["mass"]).power_w
    assert m["refCurrent"] * m["refVoltage"] == pytest.approx(expected, rel=0.01)


def test_motors_follow_ardupilot_quad_x(design):
    m = frame_model(design)
    # motors 1 and 2 turn counter-clockwise, 3 and 4 clockwise
    assert [m[f"motor{i}_yaw"] for i in range(1, 5)] == [1.0, 1.0, -1.0, -1.0]
    # front right, back left, front left, back right in FRD (y is to the RIGHT)
    assert m["motor1_position"][0] > 0 and m["motor1_position"][1] > 0
    assert m["motor2_position"][0] < 0 and m["motor2_position"][1] < 0
    for i in range(1, 5):
        assert m[f"motor{i}_vector"] == [0.0, 0.0, -1.0]


def test_committed_model_is_current(design, tmp_path):
    """`python -m oad.sitl_model` writes these two files. If the design moves
    and nobody reruns it, every simulation is of the previous aircraft."""
    assert json.loads(MODEL_JSON.read_text()) == json.loads(
        write_frame_model(tmp_path / "m.json", design).read_text())
    assert SITL_PARM.read_text() == write_params(tmp_path / "p.parm", design,
                                                 header=HEADER).read_text()


# ---------------------------------------------------------------- parameters
def test_simulator_file_says_not_to_fly_it():
    assert "Do not load these on an aircraft" in SITL_PARM.read_text()


def test_tank_thresholds_are_the_real_ones(design):
    """The low-tank failsafe is the thing under test, so its numbers must come
    from the aircraft's own parameter file, not be invented for simulation."""
    real = read_param_file(SPRAY_PARAMS)
    sim = sitl_params(design)
    for key in ("BATT3_CAPACITY", "BATT3_LOW_MAH", "BATT3_FS_LOW_ACT",
                "BATT3_CRT_VOLT", "BATT3_FS_CRT_ACT", "SPRAY_PUMP_RATE",
                "SPRAY_SPEED_MIN", "SERVO9_FUNCTION", "RC11_OPTION"):
        assert sim[key] == real[key], key


def test_only_the_missing_hardware_is_swapped(design):
    """DroneCAN and the belly port pin do not exist in the simulator; nothing
    else about the spray setup may change."""
    real, sim = read_param_file(SPRAY_PARAMS), spray_overlay()
    changed = {k for k in real if k in sim and sim[k] != real[k]}
    assert changed <= {"BATT3_MONITOR", "RELAY2_PIN"}
    assert sim["BATT3_MONITOR"] == 29      # Scripting, instead of 8 = DroneCAN
    assert "BATT3_SERIAL_NUM" not in sim


def test_tuning_comes_from_arrow(design):
    """The simulated aircraft flies on Arrow's gains. If this ever falls back
    to ArduPilot's defaults, the simulation is of a different aircraft."""
    tuning = arrow_tuning()
    arrow = read_param_file(ARROW_PARAMS)
    assert tuning["ATC_RAT_RLL_P"] == arrow["ATC_RAT_RLL_P"]
    assert tuning["MOT_THST_EXPO"] == arrow["MOT_THST_EXPO"]
    assert sitl_params(design)["MOT_THST_EXPO"] == arrow["MOT_THST_EXPO"]


def test_hardware_only_parameters_are_left_out():
    """Serial ports, CAN, GPS models, lidar and proximity sensors do not exist
    in this simulator and loading them only produces prearm failures."""
    for key in arrow_tuning():
        assert not key.startswith(("SERIAL", "CAN_", "GPS", "EK3", "PRX", "OA_",
                                   "RNGFND", "NET_", "BRD_", "SERVO"))


def test_pump_rate_matches_the_design(design):
    """SPRAY_PUMP_RATE is a percentage of full demand per m/s. The board turns
    full demand into `full_scale_lpm`, so this one number ties the autopilot's
    open-loop output to the application rate the field plan assumes."""
    sp = design["spray"]
    flow_per_mps = sp["target_rate_lpha"] * sp["swath_m"] * 0.006
    expected = flow_per_mps / sp["pump"]["full_scale_lpm"] * 100
    assert read_param_file(SPRAY_PARAMS)["SPRAY_PUMP_RATE"] == pytest.approx(expected, abs=0.05)


def test_tank_script_gets_the_right_numbers(design):
    p = sitl_params(design)
    assert p["SCR_USER1"] == design["spray"]["tank_volume_l"]
    assert p["SCR_USER2"] == design["spray"]["pump"]["full_scale_lpm"]
    assert p["SCR_ENABLE"] == 1


def test_simulated_pack_starts_full(design):
    """Starting the simulated battery at its nominal voltage starts it a third
    discharged: the aircraft then sinks out of the sky mid-mission."""
    p = sitl_params(design)
    pr = design["propulsion"]
    assert p["SIM_BATT_VOLTAGE"] == pytest.approx(pr["cells_series"] * pr["cell_full_v"], abs=0.1)
    assert p["BATT_LOW_VOLT"] < p["SIM_BATT_VOLTAGE"]


def test_the_tank_script_is_marked_simulator_only():
    text = TANK_SCRIPT.read_text()
    assert "NEVER load this on an aircraft" in text
    assert "SCR_USER1" in text and "SCR_USER2" in text


def test_the_permit_script_is_not_simulator_only():
    """The permit script is the one Lua file that does fly, so it must not pick
    up a simulator-only warning by accident."""
    permit = (REPO_ROOT / "firmware/ardupilot/scripts/spray_permit.lua").read_text()
    assert "NEVER load this on an aircraft" not in permit
