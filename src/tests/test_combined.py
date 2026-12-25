"""Regression tests for the combined review and isolated sensitivity screens."""

import json
from types import SimpleNamespace

import numpy as np
import pytest

from quiver import backup_tray, sensor_frame
from quiver.bay_nonlinear import seat_row
from quiver.bores import groups
from quiver.combined import DEFAULT, recipes
from quiver.combined_limits import DATA, conflicts, margins, overlap, registration
from quiver.combined_review import contacts, firmware, load, verify
from quiver.inrush import RATINGS, cases, voltage
from quiver.network_review import read
from quiver.vector_review import BASE, START, vectors


def test_replay():
    verify()


def test_recipe_scope(tmp_path):
    data, _ = recipes(DEFAULT)
    with pytest.raises(ValueError):
        path = tmp_path / "test.json"
        path.write_text(json.dumps(data | {"adapter": "../other.json"}))
        recipes(path)
    path.write_text(json.dumps(data | {"replacement": "unknown"}))
    with pytest.raises(ValueError):
        recipes(path)


def test_native_frame():
    data = load(sensor_frame.PROFILE)
    body = sensor_frame.model(data)
    holes = groups(body)
    assert len(holes["Y/4/6"]) == 4
    assert len(holes["Z/10/1.6"]) == 2
    assert body.volume == pytest.approx(65387.2693089, abs=0.0001)
    for site in holes["Z/10/1.6"]:
        assert not body.is_inside(site.start + (0, 0, 1.2))
        assert body.is_inside(site.start + (0, 0, 1.8))
    with pytest.raises(ValueError):
        sensor_frame.model(data | {"camera_relief_depth_mm": 0.1})


def test_tray():
    data = load(backup_tray.PROFILE)
    tray, envelope = backup_tray.model(data)
    assert len(groups(tray)["Z/3.3/2"]) == 4
    assert tray.distance_to(envelope) == pytest.approx(0, abs=1e-6)
    with pytest.raises(ValueError):
        backup_tray.model(data | {"radial_gap_mm": float("nan")})


def test_quadratic_probe_reproduces_second_moments():
    mesh = SimpleNamespace(
        nvertices=3,
        nedges=3,
        facets=np.arange(3)[:, None],
        edges=np.array([[0, 1, 0], [1, 2, 2]]),
        p=np.array([[0.0, 1, 0], [0.0, 0, 1], [0.0, 0, 0]]),
        boundary_facets=lambda: np.array([0]),
    )
    row = seat_row(mesh, [0.2, 0.3, 0], 2)
    x, y = np.hstack((mesh.p, mesh.p[:, mesh.edges].mean(axis=1)))[:2]
    assert row.sum() == pytest.approx(1)
    assert row @ (x * y) == pytest.approx(0.06)
    assert row @ (x**2 + y**2) == pytest.approx(0.13)
    with pytest.raises(ValueError):
        seat_row(mesh, [0.8, 0.8, 0], 2)


def test_contact_sensitivity():
    rows = list(contacts())
    assert len(rows) == 240
    for r in rows:
        assert r["travel_mm"] > 0 and 0 <= r["open_points"] <= 16

    def select(load):
        return [
            r
            for r in rows
            if r["load"] == load
            and r["order"] == 2
            and r["level"] == "medium"
            and r["force_n"] == r["preload_n"] == 1
        ]

    a, b = select("floor")
    assert 0.91 < b["travel_mm"] / a["travel_mm"] < 0.94
    a, b = select("tab")
    assert a["open_points"] == b["open_points"] == 4
    assert abs(a["travel_mm"] - b["travel_mm"]) < 0.00005


def test_output_charge():
    assert len(list(cases())) == 48
    for row in cases():
        t = row["t95_s"]
        v = RATINGS[row["ref"]][0]
        assert voltage(row, np.array([0, t, 1])) == pytest.approx([0, 0.95 * v, v])
        assert row["i2t_a2s"] > 0 and row["track_mj"] > 0


def test_stencil_clipping():
    pad = read(DATA / "pads.csv")[0]
    assert overlap(pad, 0, 0, 0) == pytest.approx(1)
    assert overlap(pad, 0.3, 0, 0) == pytest.approx(0.9)
    assert overlap(pad, 12, 0, 0) == 0
    rows = list(registration())
    assert len(rows) == 63
    assert min(rows, key=lambda r: r["minimum_pct"])["ref"] == "Z1"


def test_clearance_bounds():
    rows = list(margins())
    assert len(rows) == 108
    for side, count in (("left", 52), ("right", 6)):
        assert (
            sum(
                r["side"] == side and min(r["pack_bound_mm"], r["copper_bound_mm"]) > 0
                for r in rows
            )
            == count
        )


def test_harness_ambiguity():
    rows = list(conflicts())
    assert all(r["status"] == "HOLD" for r in rows)
    assert sum(bool(r["merged_sources"]) for r in rows) == 4
    assert sum(r["unused_to_switched"] for r in rows) == 4
    assert (
        len({r["id"] for r in rows if r["omitted"] == "W4" and not r["merged_sources"]})
        == 4
    )


def test_standby_and_vectors():
    assert firmware() == 4288
    raw = bytearray(START - BASE)
    raw[:4] = (0x24000600).to_bytes(4, "little")
    with pytest.raises(ValueError):
        vectors(raw)


def test_brep_integration_drift():
    from quiver.combined_package import compare_rows

    row = {"pair": "a", "volume_mm3": 185.0, "xmin_mm": "-1"}
    compare_rows([row], [row | {"volume_mm3": 185.00004}])
    for change in ({"volume_mm3": 185.001}, {"xmin_mm": "0"}, {"pair": "b"}):
        with pytest.raises(ValueError):
            compare_rows([row], [row | change])
    with pytest.raises(ValueError):
        compare_rows([row], [])
