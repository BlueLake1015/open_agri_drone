"""Checks for the combined CAD, PCB ground review and restart trials."""

from math import pi

import numpy as np
import pytest
from build123d import Vector
from scipy.interpolate import BPoly

from quiver import bay_elements as elements
from quiver.bores import Bore
from quiver.exit_paths import DEFAULT, arc_length, controls, geometry, split_hulls
from quiver.ground_review import samples
from quiver.installed_checks import (
    DATA,
    battery,
    load,
    pockets,
    restarts,
    returns,
    verify,
)
from quiver.network_review import read
from quiver.plug_fit import adjust, envelope
from quiver.trial_distribution import study


def test_replay():
    verify()


def test_ignore_only_expected_board_pockets(monkeypatch):
    def make(x, y, z):
        return Bore(Vector(x, y, z - 6), Vector(x, y, z), 2, "Z")

    holes = [make(x, 0, -14) for x in (-91, 0, 91)]
    holes.extend(make(x, 0, 19) for x in (-91, -49, 49, 91))
    holes.extend(
        make(x, y, -12.797) for x, y in [(-68, -119.4), (0, -63.9), (68, -119.4)]
    )
    monkeypatch.setattr(elements, "groups", lambda shape: {"Z/4/6": holes})
    assert len(elements.interfaces("2312", None)) == 7
    holes[-1] = make(68, -119.3, -12.797)
    with pytest.raises(ValueError):
        elements.interfaces("2312", None)
    holes[-1] = holes[0]
    with pytest.raises(ValueError, match="ambiguous"):
        elements.interfaces("2312", None)


def test_compare_mount_models():
    rows = list(pockets())
    assert len(rows) == 72
    assert max(abs(x["delta_mm"]) for x in rows) < 1e-6
    assert all(x["delta_open"] == 0 for x in rows)


def test_mesh_omission_is_reported_at_every_resolution():
    rows = list(battery())
    assert len(rows) == 72
    assert [r["contact"] for r in rows if r["finding"] == "mesh only"] == ["J9 P2"] * 4
    assert sum(r["mesh_mm3"] for r in rows[-18:]) == pytest.approx(1120.62683)


def test_signed_arcs():
    for s in (-1, 1):
        a, b = list(samples(1, s * 1j, 2, 0, s * pi / 2))
        assert a == pytest.approx(np.exp(1j * s * pi / 8))
        assert b == pytest.approx(np.exp(3j * s * pi / 8))
    assert list(samples(0, 8, 2)) == [2, 6]
    with pytest.raises(ValueError):
        list(samples(1000, 1000j, 4, 0, -pi / 2))


def test_ground_lengths():
    groups = list(returns())
    assert len(groups) == 32
    assert sum(r["via_count"] for r in groups) == 101
    assert max(groups, key=lambda r: r["percent"])["net"] == "/CAN_H"


def test_reject_incomplete_restarts():
    for change in (
        {"armed": True},
        {"storage_bytes": 0},
        {"matched": 1},
        {"type_changes": ["NET_P1_TYPE"]},
    ):
        record = load(DATA / "restart.json")
        record["rows"][1].update(change)
        with pytest.raises(ValueError):
            restarts(record)


def test_probes_bound_bezier_and_recover_length():
    rows = read(DATA / "depth-5/paths.csv")
    probes = geometry(load(DEFAULT))
    for row in rows:
        p, e, w = probes[row["path"]]
        assert arc_length(p) == float(row["length_mm"])
        assert abs(e.length - arc_length(p)) < 0.002
        assert w.is_valid
        c = BPoly(p[:, None, :], [0, 1])
        for i, (lo, hi) in enumerate(split_hulls(p)):
            sample = c(np.linspace(i / 16, (i + 1) / 16, 11))
            assert (sample >= lo + 3 - 1e-7).all() and (sample <= hi - 3 + 1e-7).all()


def test_bad_profiles():
    profile = load(DEFAULT)
    for change in ({"radius_mm": 0}, {"j43_offset_mm": float("nan")}, {"other": True}):
        with pytest.raises(ValueError):
            controls({"id": "HAR-0002"}, profile | change)
    with pytest.raises(ValueError):
        adjust(profile, 9)


def test_recovered_plug_solid():
    for row in read(DATA / "plugs.csv"):
        box = envelope(row)
        assert box.is_valid
        assert box.volume == pytest.approx(float(row["width_mm"]) * 5 * 15)


def test_partial_mass():
    data = load(DATA / "distribution.json")
    rows = list(study(data["prints"]))
    assert len(rows) == 9
    for r in rows:
        assert len(r["missing"]) == 16
        assert all(
            any(name.startswith(key) for name in r["missing"])
            for key in ["3310", "3320"]
        )
    data["prints"][0]["grids"][1]["core_fraction"] = 1.2
    with pytest.raises(ValueError):
        list(study(data["prints"]))


def test_restart_comparison_reads_the_initial_types(tmp_path, monkeypatch):
    from hashlib import sha256

    from quiver import restart_review as restart

    host = tmp_path / "source/build/sitl/bin/arducopter"
    host.parent.mkdir(parents=True)
    host.write_bytes(b"fixture")
    (tmp_path / "dialect.py").write_text("")
    (tmp_path / "offline").mkdir()
    (tmp_path / "offline/trials.json").write_text(
        '{"host_sha256":"' + sha256(host.read_bytes()).hexdigest() + '"}'
    )
    monkeypatch.setattr(restart, "RECORDS", tmp_path)
    monkeypatch.setattr(restart.socket, "if_nameindex", lambda: [(1, "lo")])
    monkeypatch.setattr(restart, "scenarios", lambda: [([], {"A": 1.0})])

    def fake(binary, dialect, values, folder, instance, *, inventory, eeprom):
        assert (eeprom is None) == (folder.name == "fresh")
        if eeprom:
            assert eeprom.parent.name == "fresh"
        folder.mkdir()
        (folder / "eeprom.bin").write_bytes(bytes(16384))
        return {
            "armed": False,
            "standby_confirmed": True,
            "received": values,
            "types": {"A": 4 if folder.name == "base" else 3},
        }

    monkeypatch.setattr(restart, "run_host", fake)
    output = tmp_path / "restarts.json"
    restart.exercise(tmp_path, output)
    assert [r["type_changes"] for r in load(output)["rows"]] == [[], [], ["A"]]
