"""Cross-check the battery regions, spacer geometry and documented port roles."""
from collections import Counter
import csv

import pytest
import yaml
from build123d import Box, Pos, export_stl, import_brep, import_step

from quiver import battery_fit, board_fit, endpoint_review, variant
from quiver.board_inventory import procurement
from quiver.bom import REPO_ROOT, load_bom
from quiver.bores import groups
from quiver.design import use_design
from quiver.part_review import check_stl, remove_collapsed


def rows(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def test_battery_locates_intersection_without_counting_face_contact(tmp_path):
    pack = Box(10, 10, 10)
    output = tmp_path / "contacts"
    assert battery_fit.locate({"a": Pos(9, 0, 0) * pack, "b": Pos(-10, 0, 0) * pack}, pack, output) == 1
    piece, = rows(output / "contacts.csv")
    assert piece["part"] == "a"
    assert float(piece["volume_mm3"]) == pytest.approx(100)
    assert [float(piece[k]) for k in ("xmin_mm", "xmax_mm")] == pytest.approx([4, 5])
    assert [r["overlap"] for r in rows(output / "summary.csv")] == ["True", "False"]
    assert not (output / "b_against_3410.step").exists()


def test_battery_contacts_agree_with_full_scan():
    folder = REPO_ROOT / "verification"
    scan = rows(folder / "fit-review/pairs.csv")
    pieces = rows(folder / "battery-fit/contacts.csv")
    assert len(pieces) == 23
    for total in rows(folder / "battery-fit/summary.csv"):
        key = total["part"]
        pair, = [r for r in scan if r["left"].startswith(key) and r["right"].startswith("3410")]
        volumes = [float(p["volume_mm3"]) for p in pieces if p["part"] == key]
        assert len(volumes) == int(total["pieces"])
        assert sum(volumes) == pytest.approx(float(pair["overlap_sum_mm3"]), abs=1e-5)
        assert total["overlap_sum_mm3"] == pair["overlap_sum_mm3"]


def test_spacer_depth_preserves_notch_and_couples_plate_and_board(tmp_path):
    study = variant.resolve(variant.profile_path("spacers"))
    design, resized = variant.build_models(study, tmp_path)
    assert set(resized) == {"2111", "2131"}
    assert import_step(resized["2111"][0]).bounding_box().size.X == pytest.approx(32)
    assert import_step(resized["2131"][0]).bounding_box().size.Z == pytest.approx(28)
    with use_design(design):
        checks = board_fit.check_spacers()
        assert {r["site"] for r in checks} == {"left", "right", "bottom"}
        assert not any(r["misaligned"] for r in checks)
        board = dict(board_fit.attachment_boards())["bottom"]
        plate = board_fit.mounts().children[5]
        assert board_fit.hole_error(board, plate, "bottom") < board_fit.LENGTH_EPS_MM
    assert board_fit.check_spacers()[2]["plate_error_mm"] == pytest.approx(0.0804276)


@pytest.mark.parametrize("data", [
    {"spacer_depth_mm": {"2131": 9.3}}, {"spacer_depth_mm": {"2111": True}},
    {"bottom_plate_shift_y_mm": float("inf")},
    {"spacer_depth_mm": {"2111": 31}, "bore_diameters_mm": {"2111": {"X/3.3/30": 3.2}}},
])
def test_bad_spacer_controls(tmp_path, data):
    (tmp_path / "profile.yaml").write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError):
        variant.resolve(tmp_path)


@pytest.mark.parametrize("key,group,diameter", [
    ("2111", "X/3.3/30", 3.4), ("2131", "Z/3.3/30", 3.4), ("2211", "X/5.6/8.2", 5.7),
    ("2313", "Z/4/6", 3.9), ("2321", "Z/4/6", 4.1),
])
def test_bore_trial_reopens_and_meshes(tmp_path, key, group, diameter):
    data = {"bore_diameters_mm": {key: {group: diameter}}}
    (tmp_path / "profile.yaml").write_text(yaml.safe_dump(data))
    _, outputs = variant.build_models(variant.resolve(tmp_path), tmp_path)
    solid = import_brep(outputs[key][0])
    axis, _, length = group.split("/")
    assert groups(solid)[f"{axis}/{diameter}/{length}"]
    mesh = tmp_path / "test.stl"
    assert export_stl(solid, mesh, tolerance=0.01, angular_tolerance=0.1)
    remove_collapsed(mesh)
    assert check_stl(mesh, solid.volume) > 0


def test_endpoint_scope_and_missing_supplier_code():
    assert procurement({"Mouser Part Number": " N/A "}, "")[4] == ""
    folder = REPO_ROOT / "verification"
    pin_rows = [r for r in rows(folder / "harness-pins.csv") if r["id"] == "HAR-0021"]
    records, issues = endpoint_review.compare_endpoint(21, pin_rows, load_bom().by_id(), {}, [])
    assert len(records) == 4 and not issues
    here4 = variant.resolve(variant.profile_path("here4"))
    records, issues = endpoint_review.compare_endpoint(21, pin_rows, here4.bom.by_id(), {}, [])
    assert "device outside reference" in issues
    assert all(not row[-1] and row[-2] == "unverified" for row in records)
    actual = rows(folder / "endpoints.csv")
    assert len(actual) == 57
    assert Counter(row["comparison"] for row in actual)["same serial role"] == 4
    assert endpoint_review.role_review("CAN1_H", "CAN_L") == "role differs"
    assert endpoint_review.role_review("/UART5_RX_TEL2", "RX") == "same serial role"
    assert endpoint_review.role_review("/UART5_RX_TEL2", "TX") == "complementary serial labels"
    assert endpoint_review.role_review("ETH1_0A-", "TX+") == "polarity differs"
