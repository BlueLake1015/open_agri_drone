"""Static seating, parallel recovery, supplier and profile regression tests."""
import csv
from decimal import Decimal
import json

import numpy as np
import pytest
from build123d import Box, Compound, export_stl

from quiver import interference, parameter_review, print_budget, seating, terminal_review
from quiver.bom import REPO_ROOT
from quiver.design import Design, use_design
from quiver.harness_review import GUIDE, sections, tables
from quiver.variant import profile_path, resolve

REPORT = REPO_ROOT / "verification/seating-review"


def records(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def test_reference_and_optional_registration(tmp_path):
    trial = resolve(profile_path("seating-review"))
    assert trial.design.register_faces and not resolve(profile_path("integrated-review")).design.register_faces
    assert trial.masses["2420"] == 19
    for invalid in ("register_faces: 1", "register_faces: true", "repair_cap: true\nregister_faces: true\n"
                    'bore_diameters_mm: {"2411": {"Y/4/6.5": 4.1}}'):
        (tmp_path / "profile.yaml").write_text(invalid)
        with pytest.raises(ValueError, match="register_faces"):
            resolve(tmp_path)


def test_matching_plane_guard(monkeypatch):
    monkeypatch.setitem(seating.SEATS, "test", [(2, 0, 100, 1)])
    with use_design(Design(register_faces=True)):
        block = Box(10, 10, 2).translate((0, 0, 0.99995))
        assert seating.register(block, "test").bounding_box().min.Z == pytest.approx(0, abs=1e-8)
        with pytest.raises(ValueError, match="unrecognized"):
            seating.register(block.translate((0, 0, 0.001)), "test")
        with pytest.raises(ValueError, match="unrecognized"):
            seating.register(Box(11, 10, 2).translate((0, 0, 1)), "test")


def test_parallel_matches_serial_and_rejects_bad_job_count(tmp_path):
    parts = {"a": Compound([Box(1, 1, 1).translate((i*2, 0, 0)) for i in range(14)]),
             "b": Box(30, 2, 2).translate((13, 0, 0)), "c": Box(1, 1, 1).translate((0, 0, 10))}
    for jobs in (1, 2):
        assert interference.scan(parts, tmp_path / str(jobs), jobs=jobs) == 1
    for name in ("summary.json", "pairs.csv", "regions.csv"):
        assert (tmp_path / "1" / name).read_bytes() == (tmp_path / "2" / name).read_bytes()
    with pytest.raises(ValueError):
        interference.scan(parts, tmp_path / "invalid", jobs=0)


def test_registration_preserves_other_contacts():
    summary = json.loads((REPORT / "summary.json").read_text())
    assert summary["instance_pairs"] == 3240 and summary["incomplete"] == 0
    assert summary["overlaps"] == 13
    assert len(records(REPORT / "regions.csv")) == 34
    assert len(records(REPORT / "arms.csv")) == 4
    axes = records(REPORT / "hinges.csv")
    assert len(axes) == 8 and all(float(r["axis_error_mm"]) < 1e-5 for r in axes)
    removed = []
    for a, b in zip(records(REPORT.parent / "integrated-review/pairs.csv"), records(REPORT / "pairs.csv"), strict=True):
        assert (a["left"], a["right"]) == (b["left"], b["right"])
        if a["overlap"] != b["overlap"]:
            assert a["overlap"] == "True" and b["overlap"] == "False"
            removed.append(b["right"][:4])
        else:
            assert float(a["overlap_sum_mm3"]) == pytest.approx(float(b["overlap_sum_mm3"]), abs=0.0001)
    assert sorted(removed) == sorted(["2420"]*4 + ["3112"]*2 + ["3122"]*2 + ["3290"])


def test_phoenix_entries_match_current_guide():
    result = []
    for i, (_, section) in sections(GUIDE.read_text()).items():
        result.extend(terminal_review.review(f"HAR-{i:04}", list(tables(section))))
    entries = records(REPORT.parent / "harness-terminals.csv")
    assert len(entries) == len(result) == 17
    for row, data in zip(entries, result):
        assert list(row.values()) == [str(x) if x is not None else "" for x in data]
    assert {r["id"] for r in entries if "outside" in r["review"]} == {
        "HAR-0001", "HAR-0012", "HAR-0013", "HAR-0014"}


def test_core_volume_and_material_sensitivity(tmp_path):
    mask = np.ones((10, 12, 14), dtype=np.uint8)
    assert print_budget.core_volume(mask, 1, 2, 1) == 8*8*10
    assert mask.all()
    with pytest.raises(ValueError):
        print_budget.core_volume(mask, 1, 1.2, 1)
    path = tmp_path / "cube.stl"
    assert export_stl(Box(10, 10, 10), path)
    for fill, weight in [(0, 0.616), (1, 1)]:
        result = print_budget.estimate(path, 1000, 1, 1, 2, fill, 1)
        assert result["volume_error"] == 0
        assert result["mass_g"] == pytest.approx(weight)


def test_parameter_order_and_metadata():
    f = parameter_review.fragment
    for invalid in ("A,1\nA,2", "A,nan", "A,inf", "A,1,3", "# none"):
        with pytest.raises(ValueError):
            f(invalid)
    fragments = {parameter_review.BASE: f("A,1"), "x": f("B,2"), "y": f("B,3")}
    assert parameter_review.overlay_report(fragments)[-1]["conflicts"] == ["B"]
    assert parameter_review.compare(Decimal("2"), {"Bitmask": {"1": "a"}}) == []
    assert parameter_review.compare(Decimal("1"), {"Bitmask": {"1": "a"}})
    report = json.loads((REPORT / "parameters.json").read_text())
    archive = json.loads((REPORT.parent / "firmware.json").read_text())
    assert report["revision"] == archive["reported_revision"]
    for name, digest in report["file_sha256"].items():
        assert archive["files"]["parameters/"+name] == digest
    actual = {p.name: f(p.read_text()) for p in parameter_review.PARAMS.glob("*.param")}
    assert report["combinations"] == parameter_review.overlay_report(actual)
    assert len(report["combinations"]) == 8 and len(report["review"]) == 14
