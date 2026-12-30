import pytest

from hardware.bench.calibrate import residuals


def test_endpoint_calibration_cancels_fixed_offset_and_gain():
    assert residuals([2, 1003, 2004, 3005, 4006]) == pytest.approx([0]*5)


def test_interior_tap_is_independent_of_calibration():
    assert residuals([2, 1007, 1997, 3002, 4002]) == pytest.approx([0, .1, -.1, 0, 0])


@pytest.mark.parametrize("data", [
    [0, 1, 2, 3], [0, 1, 1, 2, 3], [0, 2, 1, 3, 4], [0, 1, 2, 3, float("inf")]
])
def test_bad_strip_readings(data):
    with pytest.raises(ValueError):
        residuals(data)
