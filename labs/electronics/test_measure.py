import math

import pytest

from .measure import position, sections


def test_ladder_cancels_stable_lead_offset():
    assert sections(2, 1000, 2004, 3005, 4002) == [998, 1004, 1001, 997]


def test_total_can_hide_bad_sections():
    measured = sections(0, 950, 2000, 3000, 4000)
    assert sum(measured) == 4000
    assert [r for r in measured if abs(r - 1000) > 10] == [950, 1050]


@pytest.mark.parametrize("x", [0.0, 0.25, 0.5, 0.9, 1.0])
def test_contact_and_leads(x):
    total = 9520
    pos = position(total + 2, total * x + 7, total * (1 - x) + 7, leads=2)
    assert pos.fraction == pytest.approx(x)
    assert pos.excess_ohm == pytest.approx(5)


def test_negative_residual_is_visible():
    assert position(10000, 4999, 4999).excess_ohm == -1


@pytest.mark.parametrize("args", [(1, 1, 1, 1), (-1, 2, 1), (100, math.nan, 40),
                                  (100, 2, 105), (100, 1, 99, 2)])
def test_bad_position(args):
    with pytest.raises(ValueError):
        position(*args)


@pytest.mark.parametrize("bad", [0, -1, math.inf, math.nan, 2100])
def test_bad_ladder(bad):
    with pytest.raises(ValueError):
        sections(0, bad, 2000, 3000, 4000)
