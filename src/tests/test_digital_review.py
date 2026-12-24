import json
import struct
from itertools import product

import numpy as np
import pytest

from quiver import bay_nonlinear as nl
from quiver import digital_review as review
from quiver.archive_order import differences
from quiver.bores import groups
from quiver.gnss_bridge import PROFILE, model
from quiver.harness_faults import trials
from quiver.j53_trial import PADS, land
from quiver.mass_box import bounds, extrema
from quiver.rail_transient import copper, transient
from quiver.startup_check import BASE, COUNT, START, constructors
from quiver.trial_profile import select


def test_replay():
    assert review.verify() == {
        "status": "HOLD",
        "rib_cases": 17,
        "joint_cases": 64,
        "readbacks": 4256,
    }


def specimen():
    xyz = np.array([[0, 0, 0], [1, 0, 0], [0, 2, 0], [0, 0, 3], [1, 2, 3]], float)
    obj = nl.Solid(
        xyz,
        np.array([[0, 1, 2, 3], [1, 2, 3, 4]]),
        {"young_mpa": 2000, "nu": 0.35, "density_kg_m3": 1250},
    )
    return xyz, obj


def test_objectivity_and_inversion():
    xyz, obj = specimen()
    rotation = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]])
    energy, force, _ = obj.evaluate((xyz @ rotation - xyz + 5).ravel())
    assert energy == pytest.approx(0, abs=1e-14)
    assert np.max(abs(force)) < 1e-10
    assert obj.mass.sum() / 3 == pytest.approx(sum(obj.volume) * 1250e-12)
    with pytest.raises(ValueError):
        obj.evaluate((-2 * xyz).ravel())


def test_tangent():
    _, obj = specimen()
    rng = np.random.default_rng(42)
    u, d = rng.standard_normal((2, 15)) * 0.05
    e, f, k = obj.evaluate(u)
    eps = 1e-5
    a, b, *_ = obj.evaluate(u + eps * d, False)
    c, h, *_ = obj.evaluate(u - eps * d, False)
    assert e > 0 and (a - c) / (2 * eps) == pytest.approx(f @ d, rel=1e-7)
    assert (b - h) / (2 * eps) == pytest.approx(k @ d, rel=1e-7, abs=1e-7)
    assert np.linalg.norm(f.reshape(-1, 3).sum(axis=0)) < 1e-9


def test_unilateral_contact():
    d = np.zeros(37)
    forces, k = nl.joint(d, 1)
    assert np.sum(forces) == pytest.approx(0)
    d[11:16] = 1
    d[18:23] = -1
    forces, k = nl.joint(d, 1)
    assert forces[11] == 401 and np.all(forces[12:16] == 0)
    assert forces[18] == 0 and k[18] == 0 and np.all(forces[19:23] < 0)
    with pytest.raises(ValueError):
        nl.joint(d, -1)


def test_centroid_box():
    rng = np.random.default_rng(37)
    xyz = rng.standard_normal((7, 3))
    low = rng.random(7) + 0.1
    high = low + rng.random(7)
    brute = np.array(
        [np.average(xyz, axis=0, weights=m) for m in product(*zip(low, high))]
    )
    assert np.allclose(extrema(low, high, xyz), [brute.min(axis=0), brute.max(axis=0)])
    with pytest.raises(ValueError):
        extrema(high, low, xyz)
    with pytest.raises(ValueError):
        bounds({})


def test_standalone_bridge():
    spec = json.loads(PROFILE.read_text())
    part = model(spec)
    assert part.is_valid and part.volume == pytest.approx(17577.741605, abs=0.001)
    assert {k: len(v) for k, v in groups(part).items()} == {
        "Z/2.6/5.7": 3,
        "Z/4/5.7": 2,
        "Z/3.2/5": 4,
    }
    assert model(dict(spec, wall_mm=3)).volume < part.volume
    with pytest.raises(ValueError):
        model(dict(spec, wall_mm=0))


def test_hidden_wires():
    cases = {(r["id"], r["links"]): r for r in trials()}
    assert cases["HAR-0003", "R2 + R33"]["hidden_opens"] == 2
    assert cases["HAR-0003", "none"]["hidden_opens"] == 0
    assert cases["HAR-0018", "none"]["merged_sources"] == "unresolved"
    assert cases["HAR-0012", "none"]["hidden_swaps"] == 2


def test_tracks():
    text = "".join(
        f"\t(segment\n\t\t(end {xy})\n\t\t(net {net})\n\t)\n" for xy, net in PADS
    )
    assert land(text).count("(segment") == 7
    with pytest.raises(ValueError):
        land(land(text))


def test_thermal_and_output():
    assert copper(10, 35, 0) == pytest.approx(2 * copper(10, 70, 0))
    assert copper(10, 35, 50) > copper(10, 35, 0)
    with pytest.raises(ValueError):
        copper(10, 0, 0)
    trace, base = transient("PS1", 5, 0.5, 1.1, False)
    opened, cut = transient("PS1", 5, 0.5, 1.1, True)
    assert cut["i2t"] < base["i2t"] and opened[-1, 2] == 0 and trace[-1, 2] > 4


def test_startup_pointers():
    raw = bytearray(4096)
    ptr = START + 4 * COUNT + 1
    struct.pack_into("<40I", raw, START - BASE, *([ptr] * COUNT))
    assert constructors(raw) == (ptr,) * COUNT
    raw[START - BASE] = 0
    with pytest.raises(ValueError):
        constructors(raw)


def test_storage_types():
    ref = {
        "armed": False,
        "standby_confirmed": True,
        "received": {"a": 1},
        "types": {"a": 2},
    }
    assert differences(ref, dict(ref, types={"a": 4}), {"a": 1})[
        "changed_type_or_value"
    ] == ["a"]
    with pytest.raises(ValueError):
        differences(ref, dict(ref, armed=True), {"a": 1})


def test_profile():
    config = {
        "status": "HOLD",
        "rib": 7,
        "copper_um": 35,
        "sink_k_w": 3,
        "load_pct": 50,
    }
    output = select(config)
    assert len(output["mechanical"]) == 3 and len(output["thermal"]) == 3
    for changes in (
        {"status": "approved"},
        {"rib": -1},
        {"sink_k_w": True},
        {"other": 3},
    ):
        with pytest.raises(ValueError):
            select(config | changes)


def test_equivalence_handles_renumbering_and_refuses_changed_connectivity():
    from types import SimpleNamespace

    from quiver.rib_equivalence import compare

    xyz, obj = specimen()
    a = SimpleNamespace(p=xyz.T, t=obj.nodes.T)
    b = SimpleNamespace(p=xyz[::-1].T, t=(4 - obj.nodes[::-1]).T)
    assert compare(a, b) == 0
    b.t[0, 0] = 4
    with pytest.raises(ValueError, match="cells"):
        compare(a, b)
