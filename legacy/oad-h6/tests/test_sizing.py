"""Sizing maths: conservation laws, known-good closed forms and sanity bounds.

Each test states WHY the number must be what it is, so the suite doubles as a
worked-answers sheet for docs/02 and docs/03.
"""
import math

import numpy as np
import pytest

from oad.config import INCH, load_design
from oad.sizing import (actuator_from_thrust, arm_radius_for_clearance, control_authority,
                        disc_area, expand_mass_budget, hover, ideal_hover_power,
                        induced_velocity, mass_properties, motor_positions, pick_awg,
                        rotor_speed_rps, size_design, tube_section, voltage_drop)


@pytest.fixture(scope="module")
def design():
    return load_design()


@pytest.fixture(scope="module")
def report(design):
    return size_design(design)


# ---------------------------------------------------------------- geometry
def test_arm_radius_hexacopter_equals_diameter_plus_clearance():
    # For n = 6, adjacent motors subtend 60 deg, so the chord is 2 R sin(30) = R.
    # The chord must be D + clearance, hence R = D + c exactly.
    assert arm_radius_for_clearance(0.5, 0.05, 6) == pytest.approx(0.55)


def test_arm_radius_quad_is_larger_for_the_same_prop():
    # A quad has 90 deg between arms: chord = R sqrt(2), so R = (D+c)/sqrt(2)...
    # which is SMALLER. Fewer, more widely spaced arms need less radius.
    assert arm_radius_for_clearance(0.5, 0.05, 4) < arm_radius_for_clearance(0.5, 0.05, 6)


def test_motor_positions_match_ardupilot_hexa_x(design):
    """ArduPilot hexa-X puts motors at 90, -90, -30, 150, 30, -150 deg measured
    clockwise from the nose (AP_MotorsMatrix.cpp). Motor 1 must therefore sit on
    the right-hand side (negative y in our y-left design frame)."""
    mp = motor_positions(1.0, "hexa_x")
    assert len(mp) == 6
    assert mp[0]["y"] == pytest.approx(-1.0)   # 90 deg -> right
    assert mp[0]["x"] == pytest.approx(0.0, abs=1e-9)
    assert mp[1]["y"] == pytest.approx(1.0)    # -90 deg -> left
    # opposite arms must be opposite and all at the same radius
    for m in mp:
        assert math.hypot(m["x"], m["y"]) == pytest.approx(1.0)
    assert sum(1 for m in mp if m["spin"] == "CW") == 3


def test_no_net_yaw_torque_at_hover(design, report):
    """Three CW and three CCW rotors at equal thrust cancel: if they did not,
    the vehicle could not hold heading without a constant yaw input."""
    spins = [m["spin"] for m in report["geometry"]["motors"]]
    assert spins.count("CW") == spins.count("CCW")


# ------------------------------------------------------------ mass & inertia
def test_mass_budget_balances(design):
    full = mass_properties(expand_mass_budget(design, include_payload=True))
    empty = mass_properties(expand_mass_budget(design, include_payload=False))
    tank = design["spray"]["tank_volume_l"]
    # water: 1 L = 1 kg
    assert full["mass"] - empty["mass"] == pytest.approx(tank, abs=1e-9)


def test_cg_is_near_the_centre(report):
    """A multirotor trims by tilting; an offset CG burns control authority and
    makes one motor run hotter. Keep |CG| within 15 mm laterally."""
    cg = report["mass"]["cg_full_m"]
    assert abs(cg[0]) < 0.015
    assert abs(cg[1]) < 0.015


def test_cg_moves_up_as_the_tank_empties(report):
    """The tank sits below the hub, so emptying it RAISES the CG. Worth knowing:
    the vehicle handles differently at the end of a pass than at the start."""
    assert report["mass"]["cg_empty_m"][2] > report["mass"]["cg_full_m"][2]


def test_inertia_matches_a_hand_calculation():
    """Two 1 kg point masses at +/-0.5 m on the y axis: Ixx = sum m y^2 = 0.5."""
    from oad.sizing import MassItem
    items = [MassItem("a", 1.0, np.array([0.0, 0.5, 0.0])),
             MassItem("b", 1.0, np.array([0.0, -0.5, 0.0]))]
    mp = mass_properties(items)
    assert mp["inertia"][0, 0] == pytest.approx(0.5)
    assert mp["inertia"][2, 2] == pytest.approx(0.5)
    assert mp["inertia"][1, 1] == pytest.approx(0.0, abs=1e-12)


def test_izz_exceeds_ixx_for_a_flat_vehicle(report):
    """Mass spread in a plane always has Izz = Ixx + Iyy (perpendicular axis),
    so yaw inertia is the biggest - which is why yaw is the slowest axis."""
    ixx, iyy, izz = report["mass"]["inertia_full_kgm2"]
    assert izz > ixx and izz > iyy


# -------------------------------------------------------------- rotor theory
def test_momentum_theory_against_closed_form():
    """T = 2 rho A v^2  =>  v = sqrt(T/(2 rho A)), P = T v."""
    T, rho, A = 100.0, 1.225, 0.25
    v = induced_velocity(T, A, rho)
    assert v == pytest.approx(math.sqrt(T / (2 * rho * A)))
    assert ideal_hover_power(T, A, rho) == pytest.approx(T * v)


def test_bigger_disc_is_always_more_efficient():
    """P ~ T^1.5 / sqrt(A): doubling the disc area cuts hover power by 1/sqrt(2).
    This is THE argument for large, slow props on a heavy sprayer."""
    p_small = ideal_hover_power(100, 0.5, 1.225)
    p_big = ideal_hover_power(100, 1.0, 1.225)
    assert p_big / p_small == pytest.approx(1 / math.sqrt(2), rel=1e-9)


def test_thrust_coefficient_round_trip():
    rho, d, ct = 1.225, 0.5588, 0.10
    n = rotor_speed_rps(30.0, ct, rho, d)
    assert ct * rho * n ** 2 * d ** 4 == pytest.approx(30.0)


def test_actuator_inversion_matches_ardupilot_curve():
    """ArduPilot: thrust = (1-expo) u + expo u^2. Our inverse must undo it."""
    for expo in (0.0, 0.3, 0.65, 1.0):
        for thrust in (0.05, 0.3, 0.55, 1.0):
            u = actuator_from_thrust(thrust, expo)
            assert (1 - expo) * u + expo * u * u == pytest.approx(thrust, abs=1e-9)
            assert 0.0 <= u <= 1.0


def test_hover_power_scales_with_mass_to_the_three_halves(design):
    h1 = hover(design, 10.0)
    h2 = hover(design, 20.0)
    assert h2.power_ideal_w / h1.power_ideal_w == pytest.approx(2 ** 1.5, rel=1e-6)


def test_hover_numbers_are_physically_sane(report):
    h = report["hover_full"]
    assert 50 < h["disc_loading_npm2"] < 250      # typical multirotor range
    assert 4 < h["induced_velocity_mps"] < 12     # downwash that moves a canopy
    assert h["tip_mach"] < 0.6                    # noise/compressibility limit
    assert 1500 < h["rotor_rpm"] < 4500
    assert h["thrust_to_weight"] >= 2.0           # the design requirement


def test_endurance_is_consistent_with_current_draw(design, report):
    usable = (design["propulsion"]["battery_capacity_ah"]
              * design["propulsion"]["battery_usable_fraction"])
    expected_min = usable / report["hover_full"]["current_a"] * 60
    assert report["endurance"]["hover_full_min"] == pytest.approx(expected_min, rel=1e-9)


def test_empty_hovers_longer_than_full(report):
    assert report["endurance"]["hover_empty_min"] > report["endurance"]["hover_full_min"]


# ------------------------------------------------------------------ structure
def test_tube_section_against_closed_form():
    s = tube_section(30.0, 27.0)
    assert s["area_mm2"] == pytest.approx(math.pi / 4 * (30 ** 2 - 27 ** 2))
    assert s["I_mm4"] == pytest.approx(math.pi / 64 * (30 ** 4 - 27 ** 4))
    assert s["J_mm4"] == pytest.approx(2 * s["I_mm4"])


def test_thin_wall_tube_beats_solid_rod_per_unit_mass():
    """Same mass, far more I: the whole reason arms are tubes."""
    tube = tube_section(30.0, 27.0)
    r = math.sqrt(tube["area_mm2"] / math.pi)         # solid rod of equal area
    solid_I = math.pi / 4 * r ** 4
    assert tube["I_mm4"] > 5 * solid_I


def test_arm_has_a_real_safety_margin(report):
    a = report["arm"]
    assert a["safety_factor"] > 3.0        # at MAXIMUM thrust, not hover
    assert a["tip_deflection_mm"] < 10.0   # visible droop upsets the IMU


def test_arm_resonance_is_clear_of_rotor_excitation(report):
    """The classic multirotor vibration problem: if the first arm bending mode
    sits on the rotor 1P or 2P frequency the IMU sees it and the EKF suffers."""
    a = report["arm"]
    for ratio in (a["freq_ratio_1p_over_fn"],
                  a["rotor_2p_hover_hz"] / a["first_bending_hz"]):
        assert not (0.8 < ratio < 1.2), "arm mode too close to rotor excitation"


# -------------------------------------------------------------------- wiring
def test_awg_choice_respects_current_density():
    from oad.sizing import AWG_AREA_MM2
    for i in (10, 40, 100, 200, 370):
        awg = pick_awg(i)
        assert i / AWG_AREA_MM2[awg] <= 7.0 + 1e-9


def test_awg_refuses_impossible_currents():
    """Silently returning the fattest wire would hide a real design problem."""
    with pytest.raises(ValueError):
        pick_awg(1000)


def test_voltage_drop_is_small_at_hover(report):
    assert report["wiring"]["battery_lead_drop_v_at_hover_0p3m"] < 0.5


def test_voltage_drop_matches_ohms_law():
    # 50 A through 0.3 m of AWG 6 (13.3 mm^2), there and back:
    r = 1.72e-8 * 0.6 / 13.3e-6
    assert voltage_drop(50, 0.3, 6) == pytest.approx(50 * r)


# ------------------------------------------------------------------- control
def test_control_authority_is_adequate(design, report):
    c = control_authority(design, mass_properties(expand_mass_budget(design)))
    # 300 deg/s^2 in roll/pitch is a common minimum for stable multirotor control
    assert math.degrees(c["roll_rad_s2"]) > 300
    assert math.degrees(c["pitch_rad_s2"]) > 300
    assert math.degrees(c["yaw_rad_s2"]) > 40
    # the recommended ArduPilot limit must be well inside the physical one
    assert c["roll_heuristic_fraction_of_physical"] < 0.5


def test_yaw_is_the_weakest_axis(design):
    """Yaw comes only from rotor drag torque, which is ~6 % of thrust torque.
    Expect an order of magnitude less authority - plan missions accordingly."""
    c = control_authority(design, mass_properties(expand_mass_budget(design)))
    assert c["yaw_rad_s2"] < c["roll_rad_s2"] / 5
