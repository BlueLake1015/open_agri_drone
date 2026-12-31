"""Regression tests for the STEP exchange files and rejected exports."""
import csv
from pathlib import Path

import ezdxf
import pytest
from build123d import Axis, Box, export_stl

from quiver.bom import REPO_ROOT
from quiver.review.part import cap_candidate, check_dxf, check_stl, generate, plate


def test_plate_rejects_wrong_stock_or_broken_profile(tmp_path):
    body = Box(10, 8, 1)
    path = tmp_path / "plate.dxf"
    with pytest.raises(ValueError, match="cross-section"):
        plate(body, 2, path)
    assert plate(body, 1, path) == 1
    doc = ezdxf.readfile(path)
    space = doc.modelspace()
    space.delete_entity(next(iter(space)))
    doc.saveas(path)
    with pytest.raises(ValueError, match="profile"):
        check_dxf(path, body.faces().sort_by(Axis.Z)[-1])


def test_mesh_rejects_wrong_volume_truncation_and_missing_face(tmp_path):
    path = tmp_path / "cube.stl"
    assert export_stl(Box(1, 1, 1), path)
    assert check_stl(path, 1) == 12
    with pytest.raises(ValueError, match="volume"):
        check_stl(path, 2)
    raw = path.read_bytes()
    path.write_bytes(raw[:-50])
    with pytest.raises(ValueError, match="binary"):
        check_stl(path, 1)
    path.write_bytes(raw[:80] + (11).to_bytes(4, "little") + raw[84:-50])
    with pytest.raises(ValueError, match="edge"):
        check_stl(path, 1)


def test_cap_repair_rejects_changed_source(tmp_path):
    with pytest.raises(ValueError, match="fresh review"):
        cap_candidate(Box(1, 1, 1), "different", tmp_path / "cap.step")


def read_parts(path: Path):
    with path.open(newline="") as stream:
        return {r["id"]: r for r in csv.DictReader(stream)}


def test_complete_part_export(tmp_path):
    generate(tmp_path)
    rows = read_parts(tmp_path / "parts.csv")
    expected = read_parts(REPO_ROOT / "verification/baselines/parts.csv")
    assert rows.keys() == expected.keys()
    assert len(list(tmp_path.glob("*.stl"))) == 12
    assert len(list(tmp_path.glob("*.dxf"))) == 4
    assert (tmp_path / "2412_review_candidate.step").is_file()
    for part, row in rows.items():
        baseline = expected[part]
        assert (tmp_path / row["file"]).is_file()
        # Triangulation order and facet count can vary across OCC builds.
        for key in ("file", "source_sha256", "gps", "qty", "material", "loops"):
            assert row[key] == baseline[key], part
        for key in ("x_mm", "y_mm", "z_mm", "volume_mm3"):
            assert float(row[key]) == pytest.approx(float(baseline[key]), abs=0.001), part


def test_tube_stock_matches_cad_and_bom():
    from collections import Counter
    from quiver.airframe_structure.landing_gear import assembly as gear
    from quiver.airframe_structure.motor_arm import assembly as arm
    from quiver.bom import load_bom

    parts = {item.id: item for item in load_bom().items() if item.sourcing == "cut-to-length"}
    lengths = {"1310": gear._VERT_TUBE_LENGTH, "1320": gear._HORIZ_TUBE_LENGTH,
               "1412": arm._TUBE_LENGTH}
    with (REPO_ROOT / "src/manufacturing/tube-stock.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == len({row["stock"] for row in rows}) == sum(p.purchase_qty for p in parts.values())
    counts = Counter()
    for row in rows:
        remaining = int(row["stock_mm"])
        for position in ("first", "second"):
            part = row[position + "_id"]
            assert str(row["stock_mm"]) in parts[part].purchase_note
            assert int(row[position + "_mm"]) == lengths[part]
            assert f"cut to {lengths[part]} mm" in parts[part].spec
            remaining -= lengths[part]
            counts[part] += 1
        assert remaining == int(row["remaining_before_losses_mm"]) > 0
    assert counts == {key: part.qty for key, part in parts.items()}
