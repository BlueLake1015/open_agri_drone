"""Regression checks for the separate 3320 artwork and sheet trials."""

import json
from collections import Counter

import numpy as np
import pytest
from scipy import sparse

from quiver.battery_edge import SOURCE
from quiver.battery_routing import PROFILE, artwork, check_changes, holes, validate
from quiver.drill_history import locations
from quiver.network_review import read
from quiver.routing_contacts import cases, response
from quiver.routing_review import DATA, bounds, measured, sheet_records, signals, verify
from quiver.routing_sheet import network, raster, solve


def test_recorded():
    verify()


def test_preserve_connector_holes():
    original = locations(SOURCE.read_text())
    for key in ["inset", "linked"]:
        text = measured(key)
        assert locations(text) == original
        assert text.count("\n\t(via\n") == SOURCE.read_text().count("\n\t(via\n") + 2
        assert ("(start 107.5 137.7)" in text) == (key == "linked")
    with pytest.raises(ValueError, match="unrecognized"):
        artwork(b"other layout", json.loads(PROFILE.read_text()))


@pytest.mark.parametrize(
    "change",
    [
        {"left_cut_mm": [4.5, 4.0071]},
        {"right_cut_mm": [-4, 4]},
        {"left_inset_mm": True},
        {"control_via_mm": [190.8, float("nan")]},
        {"ground_vias_mm": [[167, 67], [167, 67]]},
        {"ignore_checks": True},
    ],
)
def test_bad_specs(change):
    with pytest.raises(ValueError):
        validate(json.loads(PROFILE.read_text()) | change)


def test_hole_delta():
    spec = json.loads(PROFILE.read_text())
    old = Counter([("PTH", 0.3, 190.95, -146.35)])
    new = Counter(
        ("PTH", *v)
        for v in holes("T1C0.300\nT1\nX167.2Y-65.2\nX171.2Y-76.2\nX190.8Y-145.75")
    )
    check_changes(old, new, spec)
    new["PTH", 0.3, 171.2, -76.2] += 1
    with pytest.raises(ValueError):
        check_changes(old, new, spec)
    with pytest.raises(ValueError):
        list(holes("X1Y2"))


def test_corner_sensitivity():
    rows = list(bounds())
    assert len(rows) == 216
    assert min(float(r["pack_bound_mm"]) for r in rows) == pytest.approx(
        0.0074811, abs=1e-6
    )
    assert min(r["copper_bound_mm"] for r in rows) > 0.047
    assert all(r["pack_bound_mm"] > 0 for r in rows)


def test_ground_tradeoff():
    rows = {(r["variant"], r["net"]): r for r in signals()}
    assert rows["linked", "/CAN_H"]["uncovered_pct"] < 4
    assert rows["inset", "/CAN_H"]["uncovered_pct"] > 24
    assert rows["linked", "/CAN_L"]["uncovered_pct"] > 20
    assert max(r["max_nearest_mm"] for r in rows.values()) < 2.38


def test_square_conductance_and_conservation():
    # Two equal parallel paths, each made of two equal resistances.
    lap = sparse.csr_matrix(
        [[2.0, -1, -1, 0], [-1, 2, 0, -1], [-1, 0, 2, -1], [0, -1, -1, 2]]
    )
    r, error, current, v = solve(lap, [0], [3])
    assert r == pytest.approx(1)
    assert error < 1e-10
    assert np.allclose(v, [1, 0.5, 0.5, 0])
    assert np.allclose(current, [1, 0, 0, -1])
    with pytest.raises(ValueError):
        solve(lap, [0], [0])


def test_barrel_resistance():
    ids = np.arange(4).reshape(4, 1, 1)
    m = network(ids, [0.3], 20)
    r, _, _, _ = solve(m, [0], [3])
    assert r == pytest.approx(1.545 * 35 / (np.pi * 0.3 * 20))
    with pytest.raises(ValueError):
        network(ids, [0.3], 0)


def test_rebuild_raster_and_account_for_rims():
    for key in ("inset", "linked"):
        data = json.loads((DATA / key / "power.json").read_text())
        ids = raster(data, 0.2)
        row = next(
            r
            for r in read(DATA / "sheets.csv")
            if r["variant"] == key and r["pitch_mm"] == "0.2"
        )
        assert ids.max() + 1 == int(row["nodes"])


def test_contact_sweep():
    ports = sheet_records()
    rows = list(cases(ports))
    assert len(rows) == 200
    for m in ports:
        r, s = response(m["matrix"], np.zeros(5))
        r2, s2 = response(m["matrix"], np.ones(5) * 10)
        assert r2 > r and s[0] > 0.64 and 0.19 < s2[0] < 0.21
        with pytest.raises(ValueError):
            response(m["matrix"], np.full(5, -0.1))
        with pytest.raises(ValueError):
            response(np.eye(6), np.zeros(5))
