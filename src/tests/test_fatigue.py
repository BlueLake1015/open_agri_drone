"""Invented mathematical fixtures only. No aircraft material or load assumptions."""
import pytest

from quiver.fatigue import accumulate

BASE = dict(condition="synthetic", source="analytic fixture")
CURVE = [dict(**BASE, range_mpa=10, cycles_to_failure=10000), dict(**BASE, range_mpa=40, cycles_to_failure=100)]


def test_log_curve():
    case = [dict(**BASE,range_mpa=10,cycles=100), dict(**BASE,range_mpa=20,cycles=100),
            dict(**BASE,range_mpa=40,cycles=1)]
    data = accumulate(CURVE, case)
    assert data["linear_sum"] == pytest.approx(0.12)
    assert data["bins"][1]["interpolated_cycles"] == pytest.approx(1000)
    assert data["status"] == "HOLD"


@pytest.mark.parametrize("change", [dict(condition="other"),dict(source=""),dict(range_mpa=9),
                                    dict(range_mpa=41),dict(range_mpa=float("nan")),dict(cycles=-1)])
def test_bad_bins(change):
    with pytest.raises(ValueError):
        accumulate(CURVE, [dict(**BASE,range_mpa=10,cycles=1) | change])
