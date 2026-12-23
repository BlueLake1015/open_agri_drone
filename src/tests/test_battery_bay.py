"""Rebuild the nominal parts and check the recorded independent assembly scan."""

import json
from math import dist

import pytest
from build123d import import_brep

from quiver import battery_bay as bay
from quiver.bay_editor import EVIDENCE, editor, measurements
from quiver.bay_study import cases
from quiver.desk_build import REFERENCE, overlaps
from quiver.network_review import read

DATA = json.loads(bay.DEFAULT.read_text())


@pytest.mark.parametrize(
    "value", [True, None, "2", float("inf"), float("nan"), 1.49, 3.01]
)
def test_bad_floor(value):
    with pytest.raises(ValueError, match="floor_mm"):
        bay.inserts(DATA | {"floor_mm": value})


def test_missing_or_unrecognized_dimensions():
    for obj in ({}, None, DATA | {"other": 2}):
        with pytest.raises(ValueError, match="complete"):
            bay.sections(obj)


def test_native_replacements():
    parts = bay.inserts(DATA)
    assert parts["2312"].volume == pytest.approx(2277)
    assert parts["2313"].volume == pytest.approx(20434.70915)
    assert len(bay.groups(parts["2313"])["Z/4/6"]) == 2
    revised = bay.inserts(DATA | {"tab_width_mm": 35})
    assert revised["2312"].volume == pytest.approx(parts["2312"].volume)
    assert revised["2313"].volume < parts["2313"].volume


def test_replay_parts_and_seats(tmp_path):
    out = tmp_path / "bay"
    rows = bay.parts_only(DATA, out)
    expected = read(EVIDENCE / "models.csv")
    assert len(rows) == len(expected) == 4
    for actual, record in zip(rows, expected, strict=True):
        assert (actual["part"], actual["model"]) == (record["part"], record["model"])
        assert actual["bores"] == int(record["bores"])
        assert actual["volume_mm3"] == pytest.approx(
            float(record["volume_mm3"]), abs=0.01
        )
        assert abs(actual["step_delta_mm3"]) < 0.0001 * actual["volume_mm3"]
    mates = read(out / "mates.csv")
    assert mates == read(EVIDENCE / "mates.csv")
    for a, b in zip(mates[:4], mates[4:], strict=True):
        assert all(a[k] == b[k] for k in ("x_mm", "y_mm", "z_mm", "offset_mm"))
        ratio = float(b["common_mm2"]) / float(a["common_mm2"])
        assert ratio == pytest.approx(1 if float(a["z_mm"]) > 0 else 0.8846, abs=0.0001)
    assert len(mates) == 8
    # A missing bore must block the rebuild.
    with pytest.raises(ValueError, match="reference bores"):
        bay.revise(
            import_brep(out / "models/2312-center.brep"),
            "2312",
            DATA,
            bay.inserts(DATA)["2312"],
        )
    with pytest.raises(FileExistsError):
        bay.generate({}, DATA, out)


def test_local_clearance_evidence(tmp_path):
    sweep = read(EVIDENCE / "sweep.csv")
    results = list(measurements(sweep))
    assert len(results) == 19
    assert {
        case
        for (case, _), r in zip(cases(DATA), results, strict=True)
        if r["volume"] > 0
    } == {
        "window_width_mm-low",
        "back_y_mm-low",
        "floor_mm-high",
        "soffit_z_mm-low",
        "tab_base_z_mm-low",
        "tab_width_mm-high",
    }
    gaps = read(EVIDENCE / "gaps.csv")
    assert {(r["part"], r["battery_solid"]) for r in gaps} == {
        (k, i) for k in ("2312", "2313") for i in ("1", "17", "18")
    }
    for row in gaps:
        assert float(row["overlap_mm3"]) == 0
        points = [
            [float(row[p + "_" + a + "_mm"]) for a in "xyz"]
            for p in ("part", "battery")
        ]
        assert dist(*points) == pytest.approx(float(row["distance_mm"]), abs=1e-6)
    html = tmp_path / "editor.html"
    editor(html)
    assert "__BAY_DATA__" not in html.read_text()
    with pytest.raises(ValueError, match="incomplete"):
        list(measurements(sweep[:-1]))
    for change in (
        {"floor_mm": "2.2"},
        {"battery_solid": "18"},
        {"overlap_mm3": "nan"},
    ):
        with pytest.raises(ValueError, match="inconsistent"):
            list(measurements([sweep[0] | change, *sweep[1:]]))


def test_assembly_results():
    pairs = overlaps(EVIDENCE)
    board = "3320_bc_pcb-1 / 3410_battery-1"
    assert pairs == {board: overlaps(REFERENCE)[board]}
    remaining = read(EVIDENCE / "regions.csv")
    assert len(remaining) == 19
    assert remaining == [
        r for r in read(REFERENCE / "regions.csv") if r["left"].startswith("3320")
    ]
    assert read(EVIDENCE / "seating.csv") == read(
        EVIDENCE.parent / "offline/stock-seating.csv"
    )


def test_missing_contact_in_standard_scan():
    from quiver.bay_contacts import centers

    rows = read(EVIDENCE / "contacts.csv")
    grid = centers()
    assert len(rows) == len(grid) == 12
    assert sum(int(r["inside_both_of_9"]) for r in rows) == 96
    for r in rows:
        center = grid.pop((r["reference"], r["pin"]))
        assert float(r["plot_x_mm"]) == center
        assert abs(float(r["center_x_mm"]) - center) < 0.05
        assert int(r["inside_both_of_9"]) > 0
    (missing,) = [r for r in rows if not int(r["assembly_regions"])]
    assert (missing["reference"], missing["pin"], missing["inside_both_of_9"]) == (
        "J9",
        "P2",
        "9",
    )
    evidence = json.loads((EVIDENCE / "split.json").read_text())
    assert (
        evidence["cube_mm3"]
        == evidence["inside_166_mm3"]
        == evidence["inside_17_mm3"]
        == pytest.approx(0.4**3)
    )
    whole, two, three = evidence["partitions"]
    assert whole["pin_mm3"] == two["pin_mm3"] == three["pin_mm3"]
    assert (
        whole["overlap_mm3"] == 0
        and 78 < three["overlap_mm3"] < two["overlap_mm3"] < 81
    )
    for item in (whole, two, three):
        assert sum(r["overlap_mm3"] for r in item["slabs"]) == pytest.approx(
            item["overlap_mm3"], abs=1e-6
        )
