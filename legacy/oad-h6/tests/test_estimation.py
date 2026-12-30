"""Offline checks for the one-axis sensor fusion lesson."""
import numpy as np
import pytest

from oad.estimation import AxisFilter
from scripts.estimation_lab import experiment, save


def test_constant_acceleration_irregular_intervals():
    axis = AxisFilter(accel_std=0, position_std=1)
    for dt in (0.25, 0.25, 1.5):
        axis.predict(3, dt)
    np.testing.assert_allclose(axis.state, [6, 6])
    np.testing.assert_array_equal(axis.covariance, np.zeros((2, 2)))


def test_hand_calculation():
    axis = AxisFilter(accel_std=2, position_std=1)
    axis.predict(2, 1)
    np.testing.assert_allclose(axis.state, [1, 2])
    np.testing.assert_allclose(axis.covariance, [[1, 2], [2, 4]])
    assert axis.observe(3) == pytest.approx(2)
    np.testing.assert_allclose(axis.state, [2, 4])
    np.testing.assert_allclose(axis.covariance, [[0.5, 1], [1, 2]])


def test_uncertain_prior_and_covariance_over_time():
    axis = AxisFilter(accel_std=0.25, position_std=0.5, initial_position_std=1,
                      initial_velocity_std=2)
    axis.observe(1)
    np.testing.assert_allclose(axis.state, [0.8, 0])
    for i in range(500):
        axis.predict(-0.2, 0.05)
        if i % 10 == 0:
            previous = axis.covariance[0, 0]
            axis.observe(0)
            assert axis.covariance[0, 0] < previous
        np.testing.assert_allclose(axis.covariance, axis.covariance.T, atol=1e-14)
        assert np.linalg.eigvalsh(axis.covariance).min() >= -1e-14


@pytest.mark.parametrize("a, p", [(-1, 1), (0, 0), (1, -1), (np.inf, 1), (1, np.nan)])
def test_bad_sensor_noise(a, p):
    with pytest.raises(ValueError):
        AxisFilter(accel_std=a, position_std=p)


def test_invalid_observations_do_not_change_state():
    axis = AxisFilter(accel_std=1, position_std=1)
    for a, dt in [(0, 0), (1, -1), (np.nan, 1), (1, np.inf)]:
        with pytest.raises(ValueError):
            axis.predict(a, dt)
    with pytest.raises(ValueError):
        axis.observe(np.nan)
    np.testing.assert_array_equal(axis.state, [0, 0])


def test_outage_changes_fixes_only():
    intermittent = experiment()
    continuous = experiment(outage=False)
    valid = np.isfinite(intermittent["fix_m"])
    assert valid.sum() == 44
    assert np.isfinite(continuous["fix_m"]).sum() == 60
    np.testing.assert_array_equal(intermittent["fix_m"][valid], continuous["fix_m"][valid])
    np.testing.assert_array_equal(intermittent["dead_m"], continuous["dead_m"])
    gap = (intermittent["time_s"] >= 10) & (intermittent["time_s"] < 18)
    assert not valid[gap].any()
    assert np.all(np.diff(intermittent["sigma_m"][gap]) > 0)
    assert intermittent["sigma_m"][360] < intermittent["sigma_m"][359]


def test_documented_results_and_exports(tmp_path):
    data = experiment()
    for name, expected in (("dead_m", 1.122), ("fused_m", 0.202)):
        error = data[name] - data["truth_m"]
        assert np.sqrt(np.mean(error**2)) == pytest.approx(expected, abs=0.0005)
    save(data, tmp_path)
    assert (tmp_path / "cart.png").read_bytes().startswith(b"\x89PNG")
    rows = np.genfromtxt(tmp_path / "cart.csv", delimiter=",", names=True)
    for key in data:
        np.testing.assert_allclose(rows[key], data[key], equal_nan=True)
