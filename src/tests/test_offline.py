import json
from datetime import date
from hashlib import sha256
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import numpy as np
import pytest
from build123d import Solid, export_brep

from quiver import (
    active_rails,
    archive_sim,
    assembly_checks,
    feature_stock,
    frame,
    joint_fea,
    load_records,
    local_desk,
    offline,
    variant,
)
from quiver.desk_records import application
from quiver.fatigue import accumulate
from quiver.inspection_review import write
from quiver.network_review import read


def test_audit():
    assert offline.audit() == {
        "status": "HOLD",
        "archive_readbacks": 2128,
        "stock_bodies": 9,
        "axes": 46,
        "cases": 72,
        "native_objects": 624,
    }
    assert len(list(offline.insert_screen())) == 64
    assert sum(r["delta_mm"] < 0 for r in offline.insert_screen()) == 11


def test_no_armed_results():
    case = json.loads((offline.FOLDER / "trials.json").read_text())["cases"][0]
    with pytest.raises(ValueError):
        archive_sim.compare({}, dict(case["host"], armed=True))
    assert archive_sim.compare({"missing": 1}, case["host"])["missing"] == ["missing"]


def test_spacer(tmp_path):
    study = variant.resolve(variant.profile_path("native-passage"))
    obj = frame.cable_spacer(
        json.loads(study.sketches["2131"].read_text()),
        30,
        study.cable,
        tmp_path / "spacer.step",
    )
    assert obj.is_valid and obj.volume == pytest.approx(60705.12328, abs=0.001)
    assert obj.bounding_box().max.Z == pytest.approx(-125)
    for value in (0, -1, float("nan"), 10):
        with pytest.raises(ValueError):
            frame.cable_dimensions(dict(study.cable, wall=value), 30)


def test_stock_rebuild(tmp_path):
    blank = tmp_path / "2211.brep"
    export_brep(Solid.make_box(20, 20, 10), blank)
    shape = {"axis": "Z", "start": [5, 5, 0], "depth": 10, "diameter": 3}
    spec = {
        "part": "2211",
        "source_volume_mm3": 4000,
        "source_area_mm2": 1600,
        "stock_sha256": sha256(blank.read_bytes()).hexdigest(),
        "bores": {"Z/3/10/1": shape},
    }
    name = tmp_path / "2211.json"
    name.write_text(json.dumps(spec))
    dest = tmp_path / "new"
    dest.mkdir()
    r = feature_stock.rebuild("2211", tmp_path, dest)
    assert r["volume_delta_mm3"] == pytest.approx(-22.5 * np.pi)
    shape["start"] = [15, 25, 0]
    name.write_text(json.dumps(spec))
    with pytest.raises(ValueError):
        feature_stock.rebuild("2211", tmp_path, dest)
    blank.write_bytes(b"bad")
    with pytest.raises(ValueError, match="wrong stock"):
        feature_stock.rebuild("2211", tmp_path, dest)


def test_rivet_geometry():
    rows = read(offline.FOLDER / "axes.csv")
    assert max(float(r["delta_mm"]) for r in rows) < 0.00005
    assert len({(r["plate"], r["x_mm"], r["y_mm"]) for r in rows}) == 46
    assert assembly_checks.residual(rows[1], 0, 0, 0, 4) > 0
    assert assembly_checks.residual(rows[1], 0.1, 0.01, 0, 4) < 0
    with pytest.raises(ValueError):
        assembly_checks.residual(rows[1], -1, 0, 0, 4)


def test_condensation():
    c = np.diag([1.0, 2.0, 3.0])
    m = np.eye(3)
    links = np.array([[1.0, -1.0, 0.0], [0.0, 1.0, -1.0]])
    free = joint_fea.reduced(c, m, links, range(3), 0, False)
    coupled = joint_fea.reduced(c, m, links, range(3), 3, False)
    assert [r["compliance"] for r in free] == pytest.approx([1.0, 2.0, 3.0])
    assert all(
        0 < b["compliance"] < a["compliance"]
        for a, b in zip(free, coupled, strict=True)
    )
    assert min(r["first_hz"] for r in coupled) > 0


def test_mesh_convergence():
    rows = read(offline.FOLDER / "coupled.csv")
    assert max(float(r["max_balance_error"]) for r in rows) < 1e-6
    for coarse, fine in zip(rows[24:48], rows[48:], strict=True):
        assert float(coarse["compliance"]) == pytest.approx(
            float(fine["compliance"]), rel=0.006
        )


def test_converter_balance():
    for row in read(offline.FOLDER / "rails.csv"):
        spec = next(s for s in active_rails.PARTS if s[0] == row["ref"])
        p = active_rails.path(
            spec,
            float(row["fraction"]),
            row["slope_case"] == "max",
            float(row["path_ohm"]),
        )
        assert p["output"] == pytest.approx(float(row["spice_v"]))
        assert p["input_w"] == pytest.approx(
            p["output"] * p["current"] + p["trace_loss"] + p["converter_loss"]
        )
    with pytest.raises(ValueError):
        active_rails.path(active_rails.PARTS[0], -0.2, True, 0.1)


def test_wire_inertia():
    m, p, I = load_records.wire_term([0, 0, 0], [1000, 0, 0], 12)
    assert m == pytest.approx(12)
    assert np.allclose(p, [500, 0, 0])
    assert np.allclose(I, np.diag([0, 1e6, 1e6]))
    with pytest.raises(ValueError):
        load_records.wire_term([0, 0, 0], [0, 0, 0], 12)


def test_nested_totals():
    r = {
        "instance": "3320_bc_pcb-1",
        "source": "test",
        "reviewer": "R",
        "gross_g": 123,
        "3324": 40,
        "3251": "",
        "3312": "",
        "3313": "",
        "3330": "",
        "3332": "",
    }
    terms, report = load_records.nested([r], [r])
    assert terms[r["instance"]] == 123 and report[0]["remaining_g"] == 83
    for data in [[r, r], [r | {"3312": 2}], [r | {"3324": 150}]]:
        with pytest.raises(ValueError):
            load_records.nested(data, [r])


def test_rainflow():
    rows = [
        {"source": "fixture", "condition": "uniform", "seconds": i, "stress_mpa": x}
        for i, x in enumerate([0, 1, 1, 4, 2, 3, 0])
    ]
    spectrum = load_records.spectrum(rows)
    assert [(r["range_mpa"], r["cycles"]) for r in spectrum] == [(1, 1), (4, 1)]
    curve = [
        {
            "source": "test",
            "condition": "uniform",
            "range_mpa": x,
            "cycles_to_failure": n,
        }
        for x, n in [(1, 1000), (4, 100)]
    ]
    assert accumulate(curve, spectrum)["linear_sum"] == pytest.approx(0.011)
    with pytest.raises(ValueError):
        load_records.spectrum(rows[::-1])


def test_loopback():
    with local_desk.Host('<script id="data"></script><script></script>') as host:
        thread = Thread(target=host.serve_forever)
        thread.start()
        try:
            url = f"http://{host.host}"
            with pytest.raises(HTTPError) as err:
                urlopen(Request(url + "/parts", data=b"zip"), timeout=2)
            assert err.value.code == 403
            with urlopen(
                Request(url + "/status", headers={"X-PT3-Session": host.token}),
                timeout=2,
            ) as r:
                assert json.load(r) == {"state": "idle"}
        finally:
            host.shutdown()
            thread.join()


def test_linked_reviews(tmp_path):
    revision = "test"
    offline.make_records(tmp_path, revision)
    for f in ("revision", "handover"):
        (tmp_path / (f + ".json")).write_text(json.dumps({"revision": revision}))
    write(tmp_path / "application.csv", application())
    records = [
        dict(**r, **dict.fromkeys(offline.DECISION, ""))
        for r in read(offline.DESK.parent / "handover/hazards.csv")
    ]
    write(tmp_path / "hazards.csv", records)
    results = offline.crosscheck(tmp_path, date(2026, 12, 23))
    assert len(results["hazards"]) == 13 and len(results["application"]) == 15
    assert all(r["scope"] == "pending" for r in results["scope"])
    (tmp_path / "revision.json").write_text(json.dumps({"revision": "wrong"}))
    with pytest.raises(ValueError):
        offline.crosscheck(tmp_path, date(2026, 12, 23))


def test_oblique_bore():
    from math import sqrt

    from build123d import Plane

    normal = [sqrt(0.75), 0, 0.5]
    spec = {
        "axis": "O",
        "direction": normal,
        "diameter": 4,
        "depth": 6,
        "start": [0, 0, 0],
    }
    bore = feature_stock.parse(spec)
    assert np.allclose(list(bore.end), np.array(normal) * 6)
    prism = Solid.make_cylinder(6, 6, Plane((0, 0, 0), z_dir=tuple(normal)))
    result = prism.cut(bore.cylinder(4))
    found = list(feature_stock.oblique(result))
    assert len(found) == 1 and found[0].length == pytest.approx(6)
    with pytest.raises(ValueError):
        feature_stock.parse(spec | {"direction": [1, 1, 1]})


def test_seat_hypotheses():
    from quiver.insert_sites import classify

    rows = read(offline.FOLDER / "seats.csv")
    assert len([r for r in rows if r["peer"]]) == 6
    assert len([r for r in rows if r["axis"] == "O"]) == 4
    assert len([r for r in rows if r["candidate_delta_mm"].startswith("-")]) == 5
    for r in rows:
        if r["axis"] == "O":
            continue
        model = feature_stock.parse(
            {
                "axis": r["axis"],
                "start": [0, 0, 0],
                "depth": float(r["length_mm"]),
                "diameter": float(r["diameter_mm"]),
            }
        )
        assert classify(r["part"], model) == r["role"]


def test_native_adapter(tmp_path):
    from quiver.adapter_recipe import generate
    from quiver.bom import REPO_ROOT

    result = generate(
        REPO_ROOT / "profiles/adapter-recipe.json", tmp_path / "generated"
    )
    prior = offline.load(offline.FOLDER / "adapter.json")
    assert result["status"] == "HOLD" and result["features"] == 16
    assert result["recipe_sha256"] == prior["recipe_sha256"]
    assert abs(result["volume_delta_mm3"]) < 0.6
    assert abs(result["step_volume_delta_mm3"]) < 0.02


def test_feature_identity():
    data = {"axis": "Z", "diameter": 3.0, "start": [0, 0, 0], "depth": 4.0}
    peer = data | {"start": [9, 0, 0]}

    def digest(a, b):
        return feature_stock.pattern_digest({"bores": {"A": a, "B": b}})

    assert digest(data, peer) == digest(peer, data)
    assert digest(data, peer) != digest(data, peer | {"depth": 4.1})


def test_stock_replay():
    snapshots = offline.load(offline.FOLDER / "stock-assembly.json")
    assert snapshots["new"] == snapshots["cleared"] == []
    assert all(r["delta_mm3"] == 0 for r in snapshots["pairs"])
    assert len(snapshots["stock"]) == 8
    for row in read(offline.FOLDER / "stock-seating.csv"):
        assert abs(float(row["residual_mm"])) < 0.0001
