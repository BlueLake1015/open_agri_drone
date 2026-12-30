"""Mass, balance and power of the Quiver with the spray unit.

Every test says why the number has to be what it is, so the file doubles as
the worked answers behind `docs/Manufacturing/Spray-Unit.md`.
"""
import math

import numpy as np
import pytest

from oad.aircraft import (MassItem, arm_radius, cruise_power_w, describe, disc_area,
                          expand_mass_budget, fit_power_model, flight_point, full_and_empty,
                          implied_rotor_efficiency, mass_properties, motor_positions,
                          pack_energy_wh, spray_sortie)
from oad.config import load_design


@pytest.fixture(scope="module")
def design():
    return load_design()


@pytest.fixture(scope="module")
def report(design):
    return describe(design)


# ---------------------------------------------------------------- geometry
def test_motor_positions_match_ardupilot_quad_x(design):
    """ArduPilot's quad X (AP_MotorsMatrix.cpp) puts motor 1 at 45 degrees
    clockwise from the nose - front right, so negative y in our y-left frame -
    and turns motors 1 and 2 counter-clockwise."""
    mp = motor_positions(design)
    assert len(mp) == 4
    assert mp[0]["x"] > 0 and mp[0]["y"] < 0        # motor 1 front right
    assert mp[0]["spin"] == "CCW" and mp[1]["spin"] == "CCW"
    assert mp[2]["spin"] == "CW" and mp[3]["spin"] == "CW"
    r = arm_radius(design)
    for m in mp:
        assert math.hypot(m["x"], m["y"]) == pytest.approx(r)


def test_no_net_yaw_torque_at_hover(design):
    """Two rotors each way cancel: otherwise the aircraft could not hold a
    heading without constant yaw input."""
    spins = [m["spin"] for m in motor_positions(design)]
    assert spins.count("CW") == spins.count("CCW") == 2


def test_propellers_do_not_overlap(design):
    """Adjacent motors are 2 * motor_xy apart; the discs must clear each other."""
    gap = 2 * design["frame"]["motor_xy_m"]
    assert gap > design["frame"]["prop_diameter_in"] * 0.0254


# ------------------------------------------------------------ mass & inertia
def test_mass_budget_balances(design):
    full, empty = full_and_empty(design)
    assert full["mass"] - empty["mass"] == pytest.approx(design["spray"]["tank_volume_l"])


def test_mass_budget_entries_are_well_formed(design):
    """A name containing a comma inside a YAML `{...}` entry quietly becomes
    three keys and loses most of the name, while the masses still add up - so
    check the keys, not just the total."""
    allowed = {"name", "mass", "position", "box", "payload", "per_arm", "z"}
    for e in design["mass_budget"]:
        assert set(e) <= allowed, f"unexpected keys in {e}"
        assert isinstance(e["name"], str) and isinstance(e["mass"], float)
        assert ("position" in e) != bool(e.get("per_arm")), f"{e['name']} needs one or the other"


def test_budget_matches_the_weighed_aircraft(design, report):
    """The aircraft part of the budget must add up to what Arrow weighed with
    the 20 Ah pack, or the spray unit margin is being measured against fiction."""
    aircraft = sum(e["mass"] * (design["frame"]["n_rotors"] if e.get("per_arm") else 1)
                   for e in design["mass_budget"]
                   if not e.get("payload") and "spray" not in e["name"]
                   and e["name"] in ("propulsion unit (motor + ESC + propeller)",
                                     "airframe, avionics, enclosure and harness",
                                     "battery 14S 20 Ah"))
    assert aircraft == pytest.approx(design["limits"]["aircraft_with_20ah_kg"], abs=0.01)


def test_take_off_mass_is_inside_mtow(report):
    """The whole project only works if a full tank still fits under 25 kg."""
    assert report["mass"]["take_off_kg"] < report["mass"]["mtow_kg"]
    assert report["mass"]["margin_to_mtow_kg"] > 0.0


def test_margin_is_small_enough_to_need_watching(report):
    """Under a kilogram of margin is a design fact, not a rounding error: a
    heavier jerrycan or a wet airframe eats it. If this ever passes a kilogram,
    someone has changed a mass without saying so."""
    assert report["mass"]["margin_to_mtow_kg"] < 1.0


def test_cg_is_centred_sideways(report):
    """A sideways offset burns control authority and runs one motor hot."""
    cg = report["mass"]["cg_full_m"]
    assert abs(cg[1]) < 0.015


def test_cg_rises_as_the_tank_empties(report):
    """The tank hangs below the frame, so emptying it raises the centre of
    gravity: the aircraft handles differently at the end of a pass."""
    assert report["mass"]["cg_empty_m"][2] > report["mass"]["cg_full_m"][2]
    assert report["mass"]["cg_shift_mm"] > 10


def test_inertia_matches_a_hand_calculation():
    """Two 1 kg point masses at +/-0.5 m on the y axis: Ixx = sum m y^2 = 0.5."""
    items = [MassItem("a", 1.0, np.array([0.0, 0.5, 0.0])),
             MassItem("b", 1.0, np.array([0.0, -0.5, 0.0]))]
    mp = mass_properties(items)
    assert mp["inertia"][0, 0] == pytest.approx(0.5)
    assert mp["inertia"][2, 2] == pytest.approx(0.5)
    assert mp["inertia"][1, 1] == pytest.approx(0.0, abs=1e-12)


def test_yaw_inertia_is_the_largest(report):
    """Mass spread in a plane gives Izz = Ixx + Iyy, so yaw is the slowest axis
    and heading changes between lanes cost the most time."""
    ixx, iyy, izz = report["mass"]["inertia_full_kgm2"]
    assert izz > ixx and izz > iyy


# ------------------------------------------------------------------- power
def test_power_model_fits_the_measured_flights(design):
    """Five flights, one constant. If a real flight ever lands more than about
    8 % off this line, the model (or the aircraft) has changed."""
    fit = fit_power_model(design)
    assert 25.0 < fit["k_w_per_kg15"] < 40.0
    assert fit["max_abs_error_pct"] < 8.0
    assert fit["n_flights"] >= 5


def test_hovering_costs_more_than_cruising(design):
    """Arrow's logs show the short hovers drawing more than the figure-eight
    cruise. Planning uses the hover fit so the answer comes out pessimistic."""
    hover = fit_power_model(design, "hover")["k_w_per_kg15"]
    cruise = fit_power_model(design, "cruise")["k_w_per_kg15"]
    assert hover > cruise


def test_power_follows_the_three_halves_law(design):
    """Momentum theory: double the mass and power goes up by 2^1.5. This is the
    assumption the whole fit rests on, so it is worth pinning."""
    assert cruise_power_w(design, 20.0) / cruise_power_w(design, 10.0) == pytest.approx(2 ** 1.5)


def test_implied_efficiency_is_believable(design, report):
    """Measured power against the momentum-theory ideal. Much above 0.75 would
    mean the measurements are too good to be true; much below 0.45 would mean
    the disc area or the fit is wrong."""
    eff = implied_rotor_efficiency(design, report["mass"]["take_off_kg"])
    assert 0.45 < eff < 0.75


def test_thrust_margin_at_take_off(design, report):
    """At 24.4 kg the aircraft should still be using little more than half of
    its thrust, or there is nothing left for wind, climb and a failed motor."""
    point = flight_point(design, report["mass"]["take_off_kg"])
    assert point.thrust_fraction < 0.75
    assert point.thrust_to_weight > 1.5


# --------------------------------------------------------------- endurance
def test_endurance_follows_from_energy_and_power(design, report):
    usable = pack_energy_wh(design) * design["propulsion"]["battery_usable_fraction"]
    expected = usable / report["full"]["power_w"] * 60
    assert report["full"]["endurance_min"] == pytest.approx(expected)


def test_empty_flies_longer_than_full(report):
    assert report["empty"]["endurance_min"] > report["full"]["endurance_min"]


def test_a_tank_fits_inside_a_battery(design):
    """Spraying one tank plus the flight out and back has to fit in the usable
    pack, with room left over, or the aircraft lands mid-pass."""
    s = spray_sortie(design)
    assert s["fraction_of_usable"] < 0.6
    assert s["sorties_per_battery"] > 1.5


def test_sortie_energy_is_less_than_flying_full_the_whole_time(design):
    """The tank drains as it sprays, so the sortie must cost less than the same
    time at take-off mass. If it does not, the mass bookkeeping is broken."""
    s = spray_sortie(design)
    full, _ = full_and_empty(design)
    worst = cruise_power_w(design, full["mass"]) * (s["spray_time_s"] + s["transit_time_s"]) / 3600
    assert s["energy_wh"] < worst


def test_disc_area_matches_the_closed_form():
    assert disc_area(0.6096) == pytest.approx(math.pi * 0.3048 ** 2)


def test_report_is_serialisable(report):
    """`describe()` feeds JSON files and the markdown report."""
    import json
    json.dumps(report)
    assert report["name"].startswith("Quiver")
