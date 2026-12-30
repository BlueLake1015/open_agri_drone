from pathlib import Path

import pytest

from scripts.check_telemetry import summarize


def test_increasing_altitude_is_negative_down_velocity(tmp_path):
    path = tmp_path / "up.csv"
    path.write_text("t,alt,vz\n5,10,0\n6,11,-2\n8,17,-4\n")
    report = summarize(path)
    assert report["duration_s"] == 3
    assert report["max_interval_s"] == 2
    assert report["altitude_change_m"] == report["integrated_rise_m"] == 7


@pytest.mark.parametrize("contents", [
    "t,vz\n", "t,alt,vz\n1,0,0\n", "t,alt,vz\n0,0,1\n0,1,1\n",
    "t,alt,vz\n1,0,1\n0,1,1\n", "t,alt,vz\n0,nan,1\n1,0,1\n",
    "t,alt,vz\n0,2,\n1,0,1\n",
])
def test_bad_timing_or_measurements(tmp_path, contents):
    path = tmp_path / "broken.csv"
    path.write_text(contents)
    with pytest.raises(ValueError):
        summarize(path)


def test_saved_simulation():
    path = Path(__file__).resolve().parents[1] / "out/sitl_test/flight.csv"
    report = summarize(path)
    assert report["samples"] == 2048
    assert report["duration_s"] == pytest.approx(204.7)
    assert report["max_interval_s"] == pytest.approx(0.1)
    assert report["residual_m"] == pytest.approx(-0.0635)
