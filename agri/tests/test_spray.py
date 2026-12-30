"""Spray hydraulics, the ArduPilot sprayer law and calibration fitting."""
import math

import numpy as np
import pytest

from oad.config import load_design
from oad.spray import (ACSprayer, ACSprayerParams, NozzleSet, PumpModel, acsprayer_pump_percent,
                       design_acsprayer_params, effective_swath, fit_pump_curve,
                       flow_required_lpm, kfactor_from_bucket, lateral_pattern,
                       nozzle_flow_lpm, nozzle_pressure_bar, open_loop_rate_error,
                       overlapped_cv, percent_to_pwm, pump_curve_eval, pump_curve_inverse,
                       rate_from_flow, work_rate_ha_per_h)


@pytest.fixture(scope="module")
def design():
    return load_design()


# ------------------------------------------------------- application rate
def test_flow_equation_against_a_hand_worked_example():
    """20 L/ha, 3 m swath, 4 m/s.
    Area per second = 3 * 4 = 12 m^2/s = 0.0012 ha/s.
    Volume per second = 20 * 0.0012 = 0.024 L/s = 1.44 L/min."""
    assert flow_required_lpm(20, 3, 4) == pytest.approx(1.44)


def test_rate_and_flow_are_inverses():
    q = flow_required_lpm(18.5, 3.2, 4.4)
    assert rate_from_flow(q, 3.2, 4.4) == pytest.approx(18.5)


def test_rate_is_infinite_when_stopped():
    """Hovering with the pump on dumps everything in one spot - the reason
    AC_Sprayer has SPRAY_SPEED_MIN and our controller has speed_min_mps."""
    assert math.isinf(rate_from_flow(1.0, 3.0, 0.0))


def test_work_rate():
    # 3 m at 4 m/s = 12 m^2/s = 4.32 ha/h of ground covered; at 70 % field
    # efficiency that is ~3 ha/h of real work
    assert work_rate_ha_per_h(3, 4, 1.0) == pytest.approx(4.32)
    assert work_rate_ha_per_h(3, 4, 0.7) == pytest.approx(3.024)


# --------------------------------------------------------------- nozzles
def test_nozzle_square_root_law():
    """Q = Q_ref sqrt(P/P_ref): FOUR times the pressure for twice the flow."""
    assert nozzle_flow_lpm(3.0, 0.4) == pytest.approx(0.4)
    assert nozzle_flow_lpm(12.0, 0.4, 3.0) == pytest.approx(0.8)
    assert nozzle_pressure_bar(0.8, 0.4, 3.0) == pytest.approx(12.0)


def test_nozzle_pressure_round_trip():
    for q in (0.1, 0.25, 0.4, 0.75):
        assert nozzle_flow_lpm(nozzle_pressure_bar(q, 0.4), 0.4) == pytest.approx(q)


def test_design_point_sits_inside_the_nozzle_window(design):
    """If the design flow needs less than p_min the fan collapses into a jet and
    the whole swath calculation is void."""
    sp = design["spray"]
    noz = NozzleSet.from_design(design)
    q = flow_required_lpm(sp["target_rate_lpha"], sp["swath_m"], sp["speed_mps"])
    lo, hi = noz.flow_window_lpm()
    assert lo < q < hi
    p = noz.nozzle_pressure(q)
    assert noz.p_min_bar <= p <= noz.p_max_bar


def test_speed_window_is_usable(design):
    """The speed range over which the nozzles stay in their pressure window.
    Outside it, rate control must change nozzles, not just pump speed.

    This window is narrow - about 3.4 to 4.0 m/s - because the Hobbywing pump
    only makes 3.5 bar, so the nozzles cannot be run far up their curve. The
    design speed has to sit inside it with enough room for the aircraft to
    hold speed in wind; it is not a wide turn-down ratio like a ground rig."""
    sp = design["spray"]
    noz = NozzleSet.from_design(design)
    lo, hi = noz.speed_window_mps(sp["target_rate_lpha"], sp["swath_m"])
    assert lo <= sp["speed_mps"] - 0.1
    assert hi >= sp["speed_mps"] + 0.1


# ------------------------------------------------------------------ pump
def test_pump_curve_monotonic_and_bounded(design):
    pump, noz = PumpModel.from_design(design), NozzleSet.from_design(design)
    flows = [pump.steady_flow(u, noz) for u in np.linspace(0, 1, 21)]
    assert flows[0] == 0.0
    assert all(b >= a - 1e-12 for a, b in zip(flows, flows[1:]))
    assert flows[-1] == pytest.approx(pump.max_flow(noz))


def test_pump_has_headroom_over_the_design_point(design):
    """Without headroom the loop saturates on the first headwind.

    The margin here is 13 %, not the 50 % a bigger pump would give. It comes
    from the catalogue curve (5 L/min open, 3.5 bar shut off, a straight line
    between them), which is all the maker publishes. MEASURE the real curve:
    if it sags, the answer is a lower ground speed, not a higher rate."""
    sp = design["spray"]
    pump, noz = PumpModel.from_design(design), NozzleSet.from_design(design)
    q = flow_required_lpm(sp["target_rate_lpha"], sp["swath_m"], sp["speed_mps"])
    assert pump.max_flow(noz) >= 1.1 * q


def test_pump_command_inverse(design):
    pump, noz = PumpModel.from_design(design), NozzleSet.from_design(design)
    for q in (0.4, 0.8, 1.0, 1.2):
        u = pump.command_for_flow(q, noz)
        assert pump.steady_flow(u, noz) == pytest.approx(q, rel=1e-6)


def test_pump_pressure_balances_the_system_curve(design):
    """At the operating point, pump pressure == nozzle + check-valve demand."""
    pump, noz = PumpModel.from_design(design), NozzleSet.from_design(design)
    u = 0.8
    q = pump.steady_flow(u, noz)
    assert pump.pressure(q, u) == pytest.approx(noz.system_pressure(q), rel=1e-6)


# ---------------------------------------------- ArduPilot AC_Sprayer replica
def test_acsprayer_pump_percent_matches_ardupilot_source():
    """AC_Sprayer.cpp: pos = ground_speed_cms * PUMP_RATE, floored by PUMP_MIN
    and capped at 100 %. Expressed in m/s that is PUMP_RATE % per m/s."""
    p = ACSprayerParams(pump_rate=10.0, pump_min=5.0)
    assert acsprayer_pump_percent(0.0, p) == 5.0       # minimum
    assert acsprayer_pump_percent(4.0, p) == 40.0
    assert acsprayer_pump_percent(20.0, p) == 100.0    # saturated


def test_percent_to_pwm_uses_the_servo_range():
    p = ACSprayerParams(servo_min=1120, servo_max=2000)
    assert percent_to_pwm(0, p) == 1120
    assert percent_to_pwm(100, p) == 2000
    assert percent_to_pwm(50, p) == 1560


def test_acsprayer_turn_on_and_off_delays():
    """100 ms above SPEED_MIN before it starts, 1000 ms below before it stops
    (AC_SPRAYER_DEFAULT_TURN_ON_DELAY / SHUT_OFF_DELAY). The asymmetry stops the
    pump chattering when the vehicle hovers around the threshold."""
    p = ACSprayerParams(pump_rate=20.0, servo_min=1120, servo_max=2000)
    s = ACSprayer(p)
    s.run(True)
    t = 0
    s.step(t, 4.0)
    assert not s.spraying                       # first sample only starts the timer
    t += 334
    s.step(t, 4.0)
    assert s.spraying                           # > 100 ms above the threshold
    t += 334
    s.step(t, 0.0)
    assert s.spraying                           # still within the shut-off delay
    for _ in range(4):
        t += 334
        s.step(t, 0.0)
    assert not s.spraying                       # > 1000 ms below


def test_acsprayer_stops_immediately_when_disabled():
    p = ACSprayerParams(pump_rate=20.0, servo_min=1120)
    s = ACSprayer(p)
    s.run(True)
    for t in range(0, 2000, 334):
        s.step(t, 4.0)
    assert s.spraying
    s.run(False)
    assert not s.spraying
    assert s.pwm == 1120


def test_generated_params_hit_the_design_point(design):
    """The whole point of design_acsprayer_params: at the design speed the
    open-loop law must deliver the target rate exactly."""
    sp = design["spray"]
    p = design_acsprayer_params(design)
    rows = open_loop_rate_error(design, p, [sp["speed_mps"]])
    assert rows[0]["rate_lpha"] == pytest.approx(sp["target_rate_lpha"], rel=0.01)


def test_open_loop_law_degrades_away_from_the_design_point(design):
    """This is WHY the project adds a closed loop: the open-loop law is only
    right at one speed, because the pump+nozzle system is not linear."""
    p = design_acsprayer_params(design)
    rows = open_loop_rate_error(design, p, [2.0, design["spray"]["speed_mps"]])
    assert abs(rows[0]["error_pct"]) > 10
    assert abs(rows[1]["error_pct"]) < 1


# ------------------------------------------------------------- calibration
def test_kfactor_from_bucket():
    assert kfactor_from_bucket(5880, 1.0) == 5880
    assert kfactor_from_bucket(2940, 0.5) == 5880


def test_fit_pump_curve_recovers_known_parameters():
    pwm = np.linspace(1000, 2000, 21)
    truth = {"pwm0": 1150.0, "a": 0.002, "b": -1e-6}
    flow = np.array([pump_curve_eval(truth, p) for p in pwm])
    fit = fit_pump_curve(pwm, flow)
    assert fit["pwm0"] == pytest.approx(truth["pwm0"], abs=2)
    assert fit["rms_lpm"] < 1e-3
    for p in (1300, 1600, 1900):
        assert pump_curve_eval(fit, p) == pytest.approx(pump_curve_eval(truth, p), abs=5e-3)


def test_fit_is_robust_to_measurement_noise():
    rng = np.random.default_rng(0)
    pwm = np.linspace(1100, 2000, 10)
    truth = {"pwm0": 1200.0, "a": 0.0025, "b": -8e-7}
    flow = np.array([pump_curve_eval(truth, p) for p in pwm])
    noisy = flow * (1 + rng.normal(0, 0.03, flow.shape))     # 3 % catch-test error
    fit = fit_pump_curve(pwm, noisy)
    for p in (1400, 1700):
        assert pump_curve_eval(fit, p) == pytest.approx(pump_curve_eval(truth, p), rel=0.08)


def test_pump_curve_inverse_round_trip():
    fit = {"pwm0": 1120.0, "a": 0.0035, "b": -1.2e-6}
    for q in (0.2, 0.7, 1.3, 1.8):
        assert pump_curve_eval(fit, pump_curve_inverse(fit, q)) == pytest.approx(q, abs=1e-9)


# ------------------------------------------------------------------ pattern
def test_pattern_integrates_to_one(design):
    x, prof = lateral_pattern(design)
    assert np.trapezoid(prof, x) == pytest.approx(1.0, rel=1e-6)


def test_pattern_is_symmetric_for_symmetric_nozzles(design):
    """The nozzles sit symmetrically about the boom centre (y = 0), so the
    deposit must be too. An asymmetric pattern means a mis-set nozzle."""
    assert sum(design["spray"]["nozzle"]["y_positions_m"]) == pytest.approx(0.0)
    x, prof = lateral_pattern(design)
    for off in (0.25, 0.5, 1.0, 2.0):
        assert np.interp(-off, x, prof) == pytest.approx(np.interp(off, x, prof), rel=1e-6)


def test_overlap_cv_improves_as_lanes_get_closer(design):
    x, prof = lateral_pattern(design)
    assert overlapped_cv(x, prof, 2.0) < overlapped_cv(x, prof, 5.0)


def test_configured_swath_matches_the_modelled_pattern(design):
    """config/quiver.yaml must not promise a swath the nozzle layout cannot
    deliver. This is the test that fails if you widen the swath without
    re-measuring the pattern."""
    x, prof = lateral_pattern(design)
    best = effective_swath(x, prof, cv_limit=0.10)
    assert design["spray"]["swath_m"] <= best["swath_m"] + 0.15


def test_uniform_pattern_tiles_perfectly():
    """A top-hat pattern tiled at exactly its own width gives CV = 0 - the
    idealisation every swath calculation silently assumes."""
    from oad.deposition import uniform_pattern
    xs, w = uniform_pattern(3.0, 301)
    dx = xs[1] - xs[0]
    prof = w / dx                     # convert weights to a density
    assert overlapped_cv(xs, prof, 3.0, back_and_forth=False) < 0.02
