import pytest

from .check_telemetry import summarize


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


def test_synthetic_trace():
    from pathlib import Path

    report = summarize(Path(__file__).with_name("synthetic.csv"))
    assert report["samples"] == 5
    assert report["duration_s"] == 4
    assert report["altitude_change_m"] == 0
    assert report["integrated_rise_m"] == 0
