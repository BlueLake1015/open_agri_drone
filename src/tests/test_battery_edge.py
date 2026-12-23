"""Regression checks for the separate 3320 corner candidate and quantitative limits."""

import json
from hashlib import sha256
from math import dist

import pytest
from build123d import Plane, Solid

from quiver import battery_edge as edge
from quiver import battery_mesh, edge_margins, edge_review
from quiver.battery_edge_fit import verify_shape, wedge
from quiver.board_review import count_findings
from quiver.desk_build import overlaps
from quiver.network_review import read

DATA = edge_review.DATA


def saved(name):
    return json.loads((DATA / (name + ".json")).read_text())


def test_changes_only_three_line_endpoints_and_two_new_chords():
    raw = edge.SOURCE.read_bytes()
    after = edge.chamfer(raw, *edge.CUT)
    source = raw.decode()
    assert edge.LINES.sub("", source).split() == edge.LINES.sub("", after).split()
    before = set(edge.LINES.findall(source))
    updated = set(edge.LINES.findall(after))
    assert len(before - updated) == 3 and len(updated - before) == 5
    assert all('(layer "Edge.Cuts")' in line for line in before ^ updated)
    assert "(start 108.25 146.720)" in after
    assert "(end 187.490 150.75)" in after
    assert edge.locations(source) == edge.locations(after)
    assert edge.chamfer(raw, *edge.CUT) == after
    with pytest.raises(ValueError, match="changed"):
        edge.chamfer(raw + b" ", *edge.CUT)


@pytest.mark.parametrize(
    "dimension", [True, "4.03", float("inf"), float("nan"), 4.0011, 3.49, 4.61]
)
def test_cut_limits(dimension):
    with pytest.raises(ValueError, match="cut"):
        edge.chamfer(edge.SOURCE.read_bytes(), 4.25, dimension)


def test_two_corner_volume_and_unexpected_shape():
    base = Solid.make_box(83.5, 20, 1.51, Plane((-41.75, -151.75, -11.8)))
    blocks = [wedge(i, *edge.CUT, -11.8) for i in (-1, 1)]
    check = verify_shape(base, base.cut(*blocks), *edge.CUT)
    assert check["removed_mm3"] == pytest.approx(25.923378)
    with pytest.raises(ValueError, match="two requested cuts"):
        verify_shape(base, base.cut(blocks[0]), *edge.CUT)


def test_board_reports():
    data = saved("board")
    assert data["source_sha256"] == sha256(edge.SOURCE.read_bytes()).hexdigest()
    assert data["status"] == "HOLD"
    assert tuple(data["cut_mm"]) == edge.CUT
    assert (
        data["connectivity"]
        == json.loads((DATA.parent / "connectivity.json").read_text())["battery_pcb"]
    )
    assert data["counts"] == [78, 9, "632", "6"]
    assert [data["drills"][k]["hits"] for k in ("PTH", "NPTH")] == [632, 6]
    for kind in ("erc", "drc"):
        assert not count_findings(saved(kind), kind)
    assert saved("comparison")["edge"] == data
    shape = saved("substrate")
    assert shape == saved("comparison")["substrate"]
    assert shape["exchange"]["status"] == "match"
    assert (
        shape["exchange"]["model_openings"]
        == shape["exchange"]["layout_openings"]
        == 161
    )
    assert shape["removed_mm3"] == pytest.approx(1.51 * edge.CUT[0] * edge.CUT[1])


def test_raw_geometry_and_reduced_guide_footprints():
    before = DATA.parent / "battery-bay"
    previous = read(before / "regions.csv")
    remaining = read(DATA / "regions.csv")
    assert len(remaining) == 17
    unchanged = [r for r in previous if r["left_solid"] != "82"]
    assert [dict(r, region=str(i)) for i, r in enumerate(unchanged)] == remaining
    pair = "3320_bc_pcb-1 / 3410_battery-1"
    assert overlaps(DATA) == {pair: pytest.approx(1042.5120255)}
    assert overlaps(before)[pair] - overlaps(DATA)[pair] == pytest.approx(8.3831599)
    assert read(DATA / "seating.csv") == read(before / "seating.csv")
    guides = read(DATA / "guides.csv")
    assert [float(r["loss_percent"]) for r in guides] == pytest.approx(
        [9.63074, 12.26046]
    )
    for r in guides:
        assert float(r["projected_before_mm2"]) - float(
            r["projected_after_mm2"]
        ) == pytest.approx(edge.CUT[0] * edge.CUT[1] / 2)


def test_copper_sweep_and_independent_mesh(tmp_path):
    data = edge_review.measurements()
    layouts = data["layouts"]
    assert sum(int(r["errors"]) == 0 for r in layouts) == 5
    for row in layouts:
        limit = min(float(row[k]["trace_or_via_mm"]) for k in ("left", "right"))
        assert (limit < edge_margins.RULE) == bool(int(row["errors"]))
        assert not int(row["warnings"])
    (trial,) = [r for r in layouts if r["candidate"]]
    assert trial["right"]["kind"] == "via"
    assert float(trial["right"]["above_rule_mm"]) == pytest.approx(0.0235641)
    gap = saved("gap")
    assert dist(gap["board_mm"], gap["plug_mm"]) == pytest.approx(gap["distance_mm"])
    assert float(trial["right"]["face_to_pack_mm"]) == pytest.approx(gap["distance_mm"])
    assert tuple(saved("mesh")["levels_mm"]) == battery_mesh.LEVELS
    assert len(data["levels"]) == 4
    for result in data["levels"]:
        assert result["pieces"] == 18
        assert result["pins"]["J9 P2"] == pytest.approx(77.82, abs=0.002)
        assert 1120 < result["total"] < 1121
    assert all(
        int(r["pieces"]) == 0
        for r in read(DATA / "mesh.csv")
        if r["board_solid"] == "82"
    )
    output = tmp_path / "view.html"
    edge_review.render(output)
    assert "__EDGE__" not in output.read_text()
    with pytest.raises(FileExistsError):
        edge_review.render(output)


def test_optional_mesh_engine():
    pytest.importorskip("manifold3d")
    a = Solid.make_box(2, 2, 2)
    b = a.translate((1, 1, 1))
    first, second = (battery_mesh.mesh(s, 0.01) for s in (a, b))
    assert (first ^ second).volume() == pytest.approx(1)


@pytest.mark.parametrize(
    "filename,field", [("mesh.csv", "overlap_mm3"), ("sweep.csv", "above_rule_mm")]
)
def test_bad_measured_data_rejected(tmp_path, filename, field):
    import csv
    import shutil

    folder = tmp_path / "archive"
    shutil.copytree(DATA, folder)
    rows = read(folder / filename)
    rows[0][field] = "nan"
    with (folder / filename).open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    with pytest.raises(ValueError):
        edge_review.measurements(folder)
