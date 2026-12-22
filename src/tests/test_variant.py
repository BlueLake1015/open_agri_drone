"""Profile isolation and propagation across parts, CAD and KiCad."""
import csv
import json
from math import pi

import pytest
import yaml
from build123d import Box, export_step, import_step

from quiver import variant
from quiver.airframe_structure.landing_gear.assembly import make_assembly as landing_gear
from quiver.airframe_structure.motor_arm.assembly import _make_arm_tube
from quiver.airframe_structure.plates.assembly import make_assembly as plates
from quiver.bom import REPO_ROOT, load_bom
from quiver.design import current, use_design


@pytest.fixture
def workspace(monkeypatch, tmp_path):
    monkeypatch.setattr(variant, "PROFILES", tmp_path / "profiles")
    monkeypatch.setattr(variant, "OUTPUT", tmp_path / "output")
    return variant.create("study", "holybro-f9p")


def configure(directory, **data):
    (directory / "profile.yaml").write_text(yaml.safe_dump(data))
    return variant.resolve(directory)


@pytest.mark.parametrize("gps,mount,unused,price", [
    ("holybro-f9p", "2331", "2333", 199), ("here4", "2333", "2331", 255),
])
def test_gps_selects_one_pair(workspace, gps, mount, unused, price):
    profile = configure(workspace, primary_gps=gps)
    items = profile.bom.by_id()
    assert mount in items and unused not in items
    assert len(items["3250"].suppliers) == 1
    assert items["3250"].unit_cost_usd == price
    assert ("here4" in items["3250"].design_ref) == (mount == "2333")
    assert len(items) == 142
    assert len(load_bom().by_id()) == 143


@pytest.mark.parametrize("data", [
    "primary_gps: invalid", "stock: {tube_wall_mm: -1}", "stock: {tube_wall_mm: true}",
    "stock: {tube_wall_mm: 15}", "stock: {sleeve_diameter_mm: 28}",
    "stock: {sleeve_length_mm: 127}", "stock: {sleeve_length_mm: .inf}",
    "plate_thickness_mm: {'1112': 0}", "plate_thickness_mm: {'3320': 1}",
    "materials: {cots: metal}", "parts: {1111: {}}", "parts: {'2333': {}}",
    "parts: {'1111': {qty: 3}}", "parts: {'1310': {material: example}}",
    "parts: {'3332': {material: example}}", "parts: {'1111': {unit_cost_usd: .nan}}",
    "parts: {'1111': {}, '1111': {}}", "foo: {}", "[]",
])
def test_rejects_bad_profile(workspace, data):
    (workspace / "profile.yaml").write_text(data)
    with pytest.raises(ValueError):
        variant.resolve(workspace)


def test_stock_changes_cad_and_bom_and_restores_context(workspace):
    profile = configure(workspace, stock={"tube_wall_mm": 1.5, "sleeve_length_mm": 60,
                                          "sleeve_diameter_mm": 42})
    for key in ("1310", "1320", "1412"):
        assert profile.bom.by_id()[key].spec.startswith("30x27 mm")
        assert profile.bom.by_id()[key].unit_cost_usd is None
    with pytest.raises(RuntimeError, match="aborted"):
        with use_design(profile.design):
            assert _make_arm_tube().volume == pytest.approx(pi * (15**2 - 13.5**2) * 360)
            children = landing_gear().children
            foam = [p for p in children if p.label.startswith("1350-")]
            assert len(foam) == 4
            for part in foam:
                assert abs(part.center().Y) == pytest.approx(220)
                assert part.volume == pytest.approx(pi * (21**2 - 15**2) * 60)
            raise RuntimeError("aborted")
    assert current.get() is None
    assert _make_arm_tube().volume == pytest.approx(pi * (15**2 - 14**2) * 360)


def test_costs_materials_and_output_isolation(workspace):
    profile = configure(workspace, materials={"3d-print": "test material"},
                        parts={"2312": {"material": "other", "unit_cost_usd": 7,
                                        "supplier": {"name": "Sample", "part_number": "A"}}})
    first = variant.run(profile)[1]
    second = variant.run(profile)[1]
    assert first != second
    assert (first / "design.json").read_bytes() == (second / "design.json").read_bytes()
    with (first / "bom.csv").open(newline="") as stream:
        rows = {r["id"]: r for r in csv.DictReader(stream)}
    assert rows["2311"]["material"] == "test material"
    assert rows["2312"]["material"] == "other"
    assert rows["2312"]["supplier"] == "Sample"
    assert rows["2312"]["unit_cost_usd"] == "7.00"
    assert not (first / "assembly.step").exists()


def test_plate_mating_surfaces_and_manifest(workspace):
    profile = configure(workspace, plate_thickness_mm={"1111": 2, "1112": 1.5, "1113": 5})
    _, output = variant.run(profile)
    manifest = json.loads((output / "design.json").read_text())
    assert len(manifest["models"]) == 3
    for model in manifest["models"].values():
        assert model["base"] == "review"
        assert import_step(output / model["path"]).is_valid
    design, _ = variant.build_models(profile, workspace)
    with use_design(design):
        for part, z in zip(plates().children, [(20, 22), (-21.5, -20), (-126, -121)], strict=True):
            box = part.bounding_box()
            assert (box.min.Z, box.max.Z) == pytest.approx(z)


def test_fork_and_replace(workspace):
    variant.fork(workspace, ["1111", "3330", "HAR-0001", "4010"])
    path, = (workspace / "local/1111").glob("*.step")
    assert export_step(Box(5, 6, 1), path)
    with pytest.raises(ValueError, match="already"):
        variant.fork(workspace, ["1111"])
    profile = variant.resolve(workspace)
    with use_design(profile.design):
        upper = plates().children[0]
        assert upper.label == "1111_upper_plate"
        assert sum(s.volume for s in upper.solids()) == pytest.approx(30)
    assert sum(s.volume for s in plates().children[0].solids()) > 70000
    assert len(profile.design.steps) == 3
    board = profile.bom.by_id()["3330"]
    assert board.production_bom is None
    assert not (REPO_ROOT / board.design_ref / "production").exists()
    assert (REPO_ROOT / board.design_ref / "recovered").is_dir()
    path.unlink()
    with pytest.raises(ValueError, match="missing"):
        variant.resolve(workspace)


def test_uneditable_sources_and_invalid_paths(workspace):
    for key in ("3332", "1310", "../outside"):
        with pytest.raises(ValueError):
            variant.fork(workspace, [key])
    with pytest.raises(ValueError):
        variant.profile_path("../escape")
    with pytest.raises(FileExistsError):
        variant.create("study", "here4")


def test_fork_all_preserves_existing_edits(workspace):
    variant.fork(workspace, ["HAR-0001"])
    guide, = (workspace / "local/HAR-0001").glob("*.mdx")
    guide.write_text("Existing custom notes")
    variant.fork(workspace, ["all"])
    profile = variant.resolve(workspace)
    assert guide.read_text() == "Existing custom notes"
    assert len(profile.design.steps) == 26
    assert len(list((workspace / "local").glob("*/*/*.kicad_pro"))) == 4
    assert not (workspace / "local/3332").exists()
    _, output = variant.run(profile)
    report = json.loads((output / "design.json").read_text())
    assert len(report["models"]) == 26
    assert "local/HAR-0001/" + guide.name in report["local_files"]
    assert "HAR-0001" in (output / "changes.csv").read_text()


def test_switch_gps_keeps_inactive_files(workspace):
    variant.fork(workspace, ["2331", "HAR-0007"])
    guide, = (workspace / "local/HAR-0007").glob("*.mdx")
    assert "## HAR-0004 -> HAR-0007" in guide.read_text()
    assert "## HAR-0008" not in guide.read_text()
    profile = configure(workspace, primary_gps="here4")
    assert profile.inactive == ["2331"]
    assert not profile.design.steps
    assert (workspace / "local/2331").exists()
    assert len(configure(workspace, primary_gps="holybro-f9p").design.steps) == 1


def test_component_catalog_detects_board_drift(workspace):
    profile = variant.resolve(workspace)
    report = variant.check_pairings(profile)
    assert report["mount"] == "2331"
    assert report["controller"]["target"] == "Pixhawk6C"
    assert report["board_models"]["3330"]["status"] == "embedded in 3310"
    assert report["board_models"]["3330"]["model_sha256"] == report["board_models"]["3310"]["model_sha256"]
    assert "differs" in report["board_models"]["3331"]["status"]
    for key in ["3310", "3320"]:
        assert report["board_models"][key]["status"] == "matches recorded files"
    variant.fork(workspace, ["3320"])
    layout, = (workspace / "local/3320").glob("*/*.kicad_pcb")
    layout.write_bytes(layout.read_bytes() + b"\n")
    report = variant.check_pairings(variant.resolve(workspace))
    assert "layout changed" in report["board_models"]["3320"]["status"]


def test_interface_candidate_is_opt_in(workspace):
    base = variant.BOARD_MODELS / "3331_attach_pcb.step"
    assert base not in variant.resolve(workspace).design.steps
    with pytest.raises(ValueError, match="attachment_board_model"):
        configure(workspace, attachment_board_model="unknown")
    study = configure(workspace, attachment_board_model="v1.4")
    assert study.design.steps[base].name == "QuiverAttachPCB_V1_4.step"
    variant.fork(workspace, ["3331"])
    (workspace / "local/3331" / base.name).touch()
    with pytest.raises(ValueError, match="choose a local model"):
        variant.resolve(workspace)


@pytest.mark.parametrize("erc,fit", [(1, 0), (0, 1), (0, 0)])
def test_combine_board_results(workspace, monkeypatch, erc, fit):
    monkeypatch.setattr("quiver.board_review.audit", lambda *args: erc)
    monkeypatch.setattr("quiver.board_fit.review", lambda *args: fit)
    status, path = variant.run(variant.resolve(workspace), boards=True, board_fit=True)
    assert status == max(erc, fit)
    assert (path / "design.json").is_file()


@pytest.mark.parametrize("offsets", [
    {"right": [0]}, {"left": [1, 2, 3]}, {"bottom": [0, False]},
    {"top": [1, 2]}, {"bottom": [float("inf"), 0]}, {"right": "00"}
])
def test_bad_attachment_offsets(workspace, offsets):
    with pytest.raises(ValueError):
        configure(workspace, attachment_offsets_mm=offsets)


def test_review_does_not_claim_skipped_checks(workspace):
    _, output = variant.run(variant.resolve(workspace))
    report = (output / "review.md").read_text()
    assert "KiCad rules and connectivity checks skipped" in report
    assert "PCB geometry checks skipped" in report
    assert "Geometry export skipped" in report
    assert "Assembly export skipped" in report
