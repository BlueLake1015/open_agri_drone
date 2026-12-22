import json
from datetime import date
from zipfile import ZipFile

import numpy as np
import pytest
import yaml
from build123d import Solid

from quiver import (
    contact_limits,
    desk_build,
    fit_budget,
    group_inventory,
    handover,
    passive_board,
    stack_study,
    surface_pads,
)
from quiver.inspection_review import FIELDS, review
from quiver.network_review import read

DATA = handover.EVIDENCE


def test_baseline():
    assert handover.check() == "HOLD"
    assert len(list(handover.circuits())) == 90
    assert len(list(handover.drill_options())) == 8
    assert len(list(handover.main_board())) == 12
    assert len(list(handover.rights())) == 167
    cables = {r["id"]: r for r in handover.cables()}
    assert len(cables) == 28
    assert (
        cables["HAR-0012"]["shared_awg"] == cables["HAR-0013"]["shared_awg"] == "none"
    )
    assert cables["HAR-0014"]["shared_awg"] == "splice and peer review"


def test_repeated_demand():
    import csv
    from io import StringIO

    from quiver import variant

    config = variant.resolve(desk_build.BASE)
    items = {
        r["id"]: r
        for r in csv.DictReader(
            StringIO(variant.render_csv(config.bom, design_fields=True))
        )
    }
    samples = list(handover.fasteners(items))
    assert len(samples) == 11 and all(r["excess"] >= 0 for r in samples)
    assert len(list(handover.hardware(items))) == 36
    assert list(handover.assembly(items))[11]["excluded"] == "2333"


def test_ball():
    pt, r = contact_limits.witness(Solid.make_box(2, 2, 2), 8)
    assert pt == pytest.approx([1, 1, 1])
    assert r == pytest.approx(0.99)
    data = read(DATA / "native.csv")
    assert len(data) == 23
    for part in ("2312", "2313", "3320"):
        assert (
            max(
                float(r["relative_translation_limit_mm"])
                for r in data
                if r["part"] == part
            )
            > 1
        )
    assert all(
        0
        < float(r["radius_mm"])
        < min(float(r["part_boundary_mm"]), float(r["pack_boundary_mm"]))
        for r in data
    )


@pytest.mark.parametrize("operation,delta", [("boss", 2), ("pocket", -2)])
def test_prism(operation, delta):
    body = Solid.make_box(10, 10, 5)
    spec = {
        "axis": "+Z",
        "center": [5, 5, 5],
        "depth": 1,
        "profile": [[-1, -1], [1, -1], [0, 1]],
        "operation": operation,
    }
    model, change = surface_pads.add(body, spec)
    assert change == pytest.approx(delta)
    assert model.volume == pytest.approx(500 + delta)
    with pytest.raises(ValueError):
        surface_pads.add(body, dict(spec, profile=[[0, 0], [0, 1], [0, 0]]))
    with pytest.raises(ValueError):
        surface_pads.add(body, dict(spec, operation="pocket", depth=6))


def test_archive(tmp_path):
    base = desk_build.BASE
    profile = yaml.safe_load((base / "profile.yaml").read_text())

    def make(filename, values):
        with ZipFile(filename, "w") as archive:
            for name in desk_build.FILES:
                archive.writestr(
                    name,
                    json.dumps(values)
                    if name == "profile.yaml"
                    else (base / name).read_bytes(),
                )
        return filename

    result = desk_build.unpack(
        make(tmp_path / "trial.zip", profile), tmp_path / "draft"
    )
    assert result.gps == "holybro-f9p"
    with pytest.raises(ValueError):
        desk_build.unpack(
            make(tmp_path / "bad.zip", dict(profile, repair_cap=False)),
            tmp_path / "other",
        )
    with ZipFile(tmp_path / "trial.zip", "a") as archive:
        archive.writestr("../x", "x")
    with pytest.raises(ValueError):
        desk_build.unpack(tmp_path / "trial.zip", tmp_path / "ignored")
    assert not (tmp_path / "x").exists()


def test_group_results():
    samples = handover.load(DATA / "groups.json")["samples"]
    assert [len(r["received"]) for r in samples.values()] == [269, 273, 271, 274, 280]
    assert len(group_inventory.evaluate(samples)) == 11
    enc = list(group_inventory.encoding(samples))
    assert len(enc) == 8 and all(
        not r["unknown"] and not r["storage_flags"] for r in enc
    )
    samples["combined"]["armed"] = True
    with pytest.raises(ValueError):
        group_inventory.evaluate(samples)


def test_port():
    branches = [
        ("a", "c", "R", 2),
        ("c", "b", "R", 4),
        ("a", "b", "R", 6),
        ("c", "d", "R", 1),
    ]
    assert passive_board.solve(branches, "a", "b", 1000) == pytest.approx((3, 3, 3))
    assert passive_board.solve(branches, "a", "z", 1000) is None
    assert passive_board.branch("R1", "4K7") == ("R", 4700)
    assert passive_board.branch("C9", "100nf")[1] == pytest.approx(1e-7)
    assert passive_board.branch("R9", "0R") == ("link", 0.01)
    with pytest.raises(ValueError):
        passive_board.branch("R2", "??")


def test_port_replay():
    rows = read(DATA / "models.csv")
    for row in rows:
        kind, value = passive_board.branch(row["ref"], row["value"])
        assert kind == row["model"]
        assert row["ohm_or_f"] == ("" if value is None else str(value))
        row["ohm_or_f"] = value
    assert len(rows) == 324
    for r, old in zip(
        passive_board.measurements(rows), read(DATA / "ports.csv"), strict=True
    ):
        for k, v in r.items():
            if isinstance(v, float):
                assert float(old[k]) == pytest.approx(v, abs=1e-8, rel=1e-6)
            else:
                assert old[k] == ("" if v is None else str(v))


def test_stack_response():
    rows = list(stack_study.plates())
    assert len(rows) == 144
    assert all(
        abs(sum(r[f"reaction_n_{k}"] for k in (1, 2, 3)) - 1) < 1e-7 for r in rows
    )
    first, second, third = rows[:3]
    assert (
        first["deflection_mm_2"]
        == second["deflection_mm_1"]
        == third["deflection_mm_1"]
        == 0
    )
    assert rows[-1]["temperature_normalized_1"] > 0
    grid = list(stack_study.scenarios(read(stack_study.UNITS)))
    assert len(grid) == 216 and grid[-1]["subtotal_g"] > grid[107]["subtotal_g"]


def test_extra_tensor():
    row = {
        "id": "wire",
        "mass_g": "1",
        "x_mm": "2",
        "y_mm": "0",
        "z_mm": "0",
        "source": "fixture",
        "reviewer": "Q",
        "Ixx_g_mm2": "1",
        "Iyy_g_mm2": "1",
        "Izz_g_mm2": "1",
        "Ixy_g_mm2": "0",
        "Ixz_g_mm2": "0",
        "Iyz_g_mm2": "0",
        "disposition": "separate",
    }
    slots = {"wire": {"instances": ""}}
    _, p, t = next(stack_study.supplement([row], slots))
    assert p.tolist() == [2, 0, 0] and np.array_equal(t, np.eye(3))
    with pytest.raises(ValueError):
        list(stack_study.supplement([row, row], slots))
    with pytest.raises(ValueError):
        list(stack_study.supplement([dict(row, Ixx_g_mm2="5")], slots))


def test_features():
    rows = [
        dict(**r, copy="design", **dict.fromkeys(FIELDS, ""))
        for r in fit_budget.features()
    ]
    assert len(rows) == 289
    assert {r["finding"] for r in review(rows, rows, None)} == {"limits pending"}
    with pytest.raises(ValueError):
        review(rows, rows[::-1], None)


def test_evidence():
    today = date(2026, 12, 22)
    blank = dict(id="1", **dict.fromkeys(handover.DECISION, ""))
    submitted = dict(
        blank,
        disposition="submitted",
        reviewer="Q",
        date="2026-10-10",
        evidence="drawing",
    )
    assert list(handover.checked([blank], [submitted], today)) == ["submitted"]
    assert list(
        handover.checked([blank], [dict(submitted, expires="2026-11-01")], today)
    ) == ["expired"]
    for row in [
        dict(submitted, reviewer=""),
        dict(submitted, id="2"),
        dict(submitted, disposition="approved"),
    ]:
        with pytest.raises(ValueError):
            list(handover.checked([blank], [row], today))


def test_budget():
    rows = list(fit_budget.forms())
    assert len(rows) == 11
    assert all(row["residual_mm"] == "" for row in fit_budget.evaluate(rows))
    for row in rows:
        row.update(
            dict.fromkeys(fit_budget.TERMS, "0.01"), basis="example", reviewer="Q"
        )
    checked = list(fit_budget.evaluate(rows))
    assert checked[0]["finding"] == "positive under submitted limits"
    assert checked[2]["finding"] == "insufficient margin"
    assert checked[6]["finding"].startswith("contact")
    rows[0]["first_part_mm"] = "-1"
    with pytest.raises(ValueError):
        list(fit_budget.evaluate(rows))


def test_pages(tmp_path):
    import xml.etree.ElementTree as ET

    rows = fit_budget.dimensions()
    rows[0].update(plus_tol_mm="0.023", minus_tol_mm="0.02", basis="test")
    fit_budget.registers(rows, tmp_path / "drawings")
    sheets = list((tmp_path / "drawings").glob("*.svg"))
    assert len(sheets) == 24
    texts = [text for sheet in sheets for text in ET.parse(sheet).getroot().itertext()]
    assert "3.323" in texts and "3.28" in texts
    assert len([t for t in texts if t in {"diameter", "depth", "face diameter"}]) == 289


def test_pattern_edit():
    from build123d import Box, Cylinder

    from quiver.bores import groups, resize

    body = Box(20, 20, 5) - Cylinder(1, 7)
    moved = resize(body, {"Z/2/5": {"diameter": 3, "offset": [1.25, -2]}})
    (hole,) = groups(moved)["Z/3/5"]
    assert tuple(hole.start) == pytest.approx((1.25, -2, -2.5))
    assert tuple(hole.end) == pytest.approx((1.25, -2, 2.5))
    for offset in ([10, 0], [0, float("nan")], [0, 0, 0], [True, 1]):
        with pytest.raises(ValueError):
            resize(body, {"Z/2/5": {"diameter": 2, "offset": offset}})
