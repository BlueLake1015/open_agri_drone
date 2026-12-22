"""Cross-check mount identities, multicopter metadata and sketch regeneration."""
from collections import Counter
import csv
from decimal import Decimal
from hashlib import sha256
import json
from math import pi

import pytest
from build123d import import_step

from quiver import frame, mount_hardware, parameter_context, parameter_review, review_package, variant
from quiver.bom import REPO_ROOT, load_bom

RECORDS = REPO_ROOT / "verification/detail-review"


def records(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def test_hardware_reconciles_every_insert_and_both_beam_regions():
    items = load_bom().by_id()
    assert sha256((REPO_ROOT / items["2311"].design_ref).read_bytes()).hexdigest() == mount_hardware.MOUNT
    parts = records(RECORDS / "hardware.csv")
    stacks = records(RECORDS / "stacks.csv")
    code = items["FAST-014"].suppliers[0].part_number
    assert len(parts) == 34 and len(stacks) == 16
    for i, row in enumerate(parts):
        assert str(i) == row["solid"]
        assert row["role"] == mount_hardware.classify(row["step_label"], code)
    for role, count in (("insert", items["FAST-024"].qty), ("screw", 12), ("spacer", items["FAST-033"].qty)):
        names = [r[role] for r in stacks if r[role]]
        assert len(names) == count
        assert sorted(names) == sorted(p["solid"] for p in parts if p["role"] == role)
    lower = [r for r in stacks if r["side"] == "lower"]
    assert len(lower) == 5
    assert all(abs(float(r["axial_intersection_mm"]) - 2.4) < 1e-5 for r in lower)
    beams = records(RECORDS / "beams.csv")
    assert len(beams) == len({(r["beam"], r["screw"]) for r in beams}) == 15
    assert {r["screw"] for r in beams} == {r["screw"] for r in lower}
    assert max(float(r["plate_offset_mm"]) for r in beams) < 1e-6
    overlap = {(r["beam"], r["screw"]): float(r["overlap_mm3"]) for r in beams if r["overlap"] == "True"}
    scan = records(RECORDS.parent / "seating-review/regions.csv")
    previous = {(r["left"], r["right_solid"]): float(r["volume_mm3"])
                for r in scan if r["right"].startswith("2311")}
    assert len(overlap) == 2 and overlap == pytest.approx(previous, abs=1e-7)
    with pytest.raises(ValueError):
        mount_hardware.classify("mystery hardware", code)


def test_ranges_stop_at_block_boundaries_and_use_multicopter_source(tmp_path):
    folder = tmp_path / "libraries/AC_AttitudeControl"
    folder.mkdir(parents=True)
    spec = {"ATC_RAT_X": {"path": "AC_AttitudeControl_Heli", "Range": {"low": "1", "high": "2"}}}
    for kind, high in (("Multi", 4), ("Heli", 2)):
        text = f"// @Param: RAT_Z\n\n// @Range: 1 5\n// @Param: RAT_X\n// @Range: 1 {high}\n"
        assert set(parameter_context.annotations(text)) == {"ATC_RAT_X"}
        (folder / f"AC_AttitudeControl_{kind}.cpp").write_text(text)
    for value, inside in ((3, True), (5, False)):
        row, = parameter_context.controller_ranges(tmp_path, spec, {"FRAME_CLASS": 1, "ATC_RAT_X": value})
        assert row["within_multi"] is inside and row["multi_line"] == 5
    spec["ATC_RAT_X"]["Range"]["low"] = "0"
    with pytest.raises(ValueError, match="no longer matches"):
        parameter_context.controller_ranges(tmp_path, spec, {"FRAME_CLASS": 1, "ATC_RAT_X": 3})


def test_context_accounts_for_all_findings_and_archived_controller_fields():
    context = json.loads((RECORDS / "parameter-context.json").read_text())
    original = json.loads((RECORDS.parent / "seating-review/parameters.json").read_text())
    base = parameter_review.fragment((parameter_review.PARAMS / parameter_review.BASE).read_text())
    assert Counter(r["parameter"] for r in context["findings"]) == Counter(r["parameter"] for r in original["review"])
    assert Counter(r["category"] for r in context["findings"]) == context["counts"]
    assert set(context["unresolved"]) == {"MOT_PWM_TYPE", "MOT_BAT_VOLT_MAX", "MOT_BAT_VOLT_MIN", "OA_OPTIONS"}
    assert not context["outside_multi"]
    assert {r["parameter"] for r in context["controller_ranges"]} == {k for k in base if k.startswith("ATC_RAT_")}
    for row in context["controller_ranges"]:
        value = base[row["parameter"]]
        assert Decimal(row["archive"]) == value
        assert Decimal(row["multi"]["low"]) <= value <= Decimal(row["multi"]["high"])


def test_bottom_sketch_preserves_notch_and_changes_one_hole(tmp_path):
    source = REPO_ROOT / load_bom().by_id()["2131"].design_ref
    original = import_step(source)
    sketch = frame.extract("2131", source)
    assert sketch == json.loads((REPO_ROOT / "profiles/spacers/sketches/2131.json").read_text())
    target = tmp_path / "trial.step"
    frame.bottom_spacer(source, 30, target, sketch)
    trial = import_step(target)
    assert trial.volume == pytest.approx(original.volume, abs=0.001)
    assert trial.area == pytest.approx(original.area, abs=0.001)
    assert len(trial.faces()) == len(original.faces())
    sketch["-Z"]["holes"][0][2] = 3.5
    frame.bottom_spacer(source, 30, target, sketch)
    assert original.volume - import_step(target).volume == pytest.approx(pi*(3.5**2-3.3**2)*30/4, abs=0.001)
    sketch["-Z"]["holes"].append([0, 20, 2])
    with pytest.raises(ValueError, match="protected wiring notch"):
        frame.bottom_spacer(source, 30, target, sketch)
    sketch["-Z"]["level"] = -154
    with pytest.raises(ValueError, match="datum"):
        frame.bottom_spacer(source, 30, target, sketch)


def test_sketch_snapshot_and_drift(tmp_path, monkeypatch):
    monkeypatch.setattr(variant, "OUTPUT", tmp_path / "output")
    (tmp_path / "profile.yaml").write_text("{}")
    variant.create_sketches(tmp_path, ["2131"])
    profile = variant.resolve(tmp_path)
    assert profile.design.spacer_depth_mm == {"2131": 30}
    with pytest.raises(ValueError, match="offline editor"):
        variant.list_bores(profile, ["2131"])
    status, directory = variant.run(profile)
    assert status == 0
    assert review_package.read_run(directory)[1]["2131"]["id"] == "2131"
    (directory / "sketches/2131.json").write_text("{}")
    with pytest.raises(ValueError, match="sketches changed"):
        review_package.read_run(directory)


def test_fastener_register_matches_all_steps_and_detects_conflicting_counts(tmp_path):
    from quiver import fastener_review as fasteners
    directory = tmp_path / "guide"
    assert fasteners.audit(directory) == 1
    for name in ("fastener-steps.csv", "fastener-totals.csv"):
        assert (directory / name).read_bytes() == (RECORDS / name).read_bytes()
    uses = records(directory / "fastener-steps.csv")
    assert len(uses) == 65 and {int(r["step"]) for r in uses} == set(range(1, 23))
    conflict, = [r for r in uses if r["comparison"] == "explicit uses exceed list"]
    assert (conflict["id"], conflict["step"], conflict["listed_qty"], conflict["explicit_uses"]) == (
        "FAST-015", "12", "4", "8")
    totals = records(directory / "fastener-totals.csv")
    assert {r["id"] for r in totals if r["comparison"] != "same total"} == {"FAST-015", "FAST-036"}
    guide = fasteners.GUIDE.read_text()
    with pytest.raises(ValueError, match="unexpected fastener"):
        list(fasteners.declarations(guide.replace("Screw 12 x4", "Screw 99 x4")))
    altered = list(fasteners.declarations(guide.replace("Screw 11 x14", "Screw 11 x15")))
    screw, = [r for r in fasteners.totals(altered, load_bom().by_id()) if r["id"] == "FAST-014"]
    assert screw["comparison"] == "different total"
