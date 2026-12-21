"""Profile repair guards, audit integrity, and independent numerical checks."""
import csv
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest
import yaml
from build123d import Box, Pos

from quiver import board_inventory, harness_review, mass, repair, review_package, variant
from quiver.bom import REPO_ROOT
from quiver.design import use_design


@pytest.mark.parametrize("data", [
    {"vendor_repairs": ["3410", "3410"]}, {"vendor_repairs": [3410]},
    {"vendor_repairs": ["3411"]}, {"seat_adapters": 1},
    {"seat_adapters": True, "plate_thickness_mm": {"1113": 5}},
    {"f9p_mount_shift_mm": float("nan")},
    {"f9p_mount_shift_mm": 1, "primary_gps": "here4"},
])
def test_review_profile_rejects_bad_settings(tmp_path, data):
    (tmp_path / "profile.yaml").write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError):
        variant.resolve(tmp_path)


def test_vendor_geometry_requires_exact_source(tmp_path):
    source = tmp_path / "different.step"
    source.write_text("changed")
    for key in repair.SOURCES:
        with pytest.raises(ValueError, match="independent review"):
            repair.rebuild(key, source, tmp_path / "test.binbrep")


def test_binary_reader_round_trip(tmp_path):
    from quiver.common import read_binary
    shape = Box(5, 6, 7)
    path = tmp_path / "review.binbrep"
    assert repair.BinTools.Write_s(shape.wrapped, str(path))
    assert repair.validate(read_binary(path), 1) == pytest.approx(210)


def test_seated_reference_surfaces():
    from quiver.airframe_structure.landing_gear.assembly import make_assembly as legs
    from quiver.airframe_structure.plates.assembly import LOWER_PLATE_Z
    from quiver.supporting_structure.equipment_mount.assembly import make_assembly as mounts
    from quiver.gps import shifted_f9p_z, F9P_RECEIVER_POSITION
    from quiver.bores import groups
    study = variant.resolve(variant.profile_path("fit-review"))
    with use_design(study.design):
        parts = [s for s in legs().children if s.label.startswith("1330")]
        assert len(parts) == 4
        for part in parts:
            assert part.bounding_box().max.Z == pytest.approx(LOWER_PLATE_Z, abs=1e-8)
        mount, = [s for s in mounts().children if s.label.startswith("2331")]
        bounds = mount.bounding_box()
        assert bounds.min.Z == pytest.approx(28.11)
        assert shifted_f9p_z(F9P_RECEIVER_POSITION[2]) - 10 == pytest.approx(bounds.max.Z)
        assert {(round(b.start.X, 3), round(b.start.Y, 3)) for b in groups(mount)["Z/3.2/5"]} == {
            (x, y) for x in (-26, 26) for y in (-18.75, 18.75)}
    assert shifted_f9p_z(0) == 0


def test_parallel_axis_and_centroid_inertia():
    shape = Pos(15, 2, 1) * Box(3, 4, 5)
    np.testing.assert_allclose(mass.inertia(shape, 60, (15, 2, 1)), np.diag([205, 170, 125]), atol=1e-9)
    np.testing.assert_allclose(mass.shift_tensor(2, (3, 0, 0)), np.diag([0, 18, 18]))


def test_plate_patch():
    skfem = pytest.importorskip("skfem")
    from quiver.plate_fea import solve_plate
    mesh = skfem.MeshTri.init_tensor(np.linspace(0, 40, 6), np.linspace(0, 15, 4))
    report, u, vm = solve_plate(mesh, 2, 1000, 0.3, 0.04)
    assert report["reaction_n"] == pytest.approx(30)
    assert report["strain_energy_n_mm"] == pytest.approx(0.6)
    np.testing.assert_allclose(vm, np.ones(mesh.nelements), atol=1e-9)
    np.testing.assert_allclose(u[0], mesh.p[0] * 0.001, atol=1e-9)
    with pytest.raises(ValueError):
        solve_plate(mesh, 1, 1000, 0.5, 0.04)


def test_courtyard_overlay_is_additive(tmp_path):
    layout = ('\t(footprint "EasyEDA_Lib:test"\n\t\t(layer "F.Cu")\n\t\t(uuid "a")\n'
              '\t\t(property "Reference" "C1")\n\t\t(pad "1" smd rect)\n\t)')
    (tmp_path / "test.kicad_mod").write_text(
        '\t(fp_rect\n\t\t(layer "F.CrtYd")\n\t\t(uuid "a")\n\t)\n')
    updated, refs = board_inventory.overlay(layout, tmp_path)
    assert refs == ["C1"]
    assert '(pad "1" smd rect)' in updated and updated.count('uuid "a"') == 1
    assert board_inventory.overlay(updated, tmp_path) == (updated, [])


def test_board_reports_match_current_sources():
    folder = REPO_ROOT / "verification"
    data = json.loads((folder / "courtyards.json").read_text())
    assert {row["rule"] for row in data["errors"]} == {"courtyards_overlap"}
    assert sorted(data["added"]) == ["C12", "C19", "D6", "J17", "U4"]
    with (folder / "components.csv").open(newline="") as stream:
        parts = list(csv.DictReader(stream))
    assert len({(row["board"], row["ref"]) for row in parts}) == len(parts)
    assert not any(row["comparison"] == "archive only" for row in parts)
    with (folder / "harness.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert {int(r["id"][4:]) for r in rows} == set(harness_review.sections(harness_review.GUIDE.read_text()))
    assert all(r["reference_review"] in ("references present", "external only") for r in rows)


def test_repeated_pins_are_visible():
    sample = """| Wire ID | Color | From: sensor | To: test | signal |
| -- | -- | -- | -- | -- |
| W1 | red | Pin 1 | 1 | a |
| W2 | blue | Pin 1 | 2 | b |
"""
    assert harness_review.pins(sample) == ["table 1 repeats from pin 1"]


def test_review_archive_costs_and_checksums(tmp_path, monkeypatch):
    monkeypatch.setattr(variant, "OUTPUT", tmp_path)
    folders = [variant.run(variant.resolve(variant.profile_path(p)))[1] for p in ("devkit", "here4")]
    target = tmp_path / "study.zip"
    review_package.pack(folders, target)
    with ZipFile(target) as bundle:
        assert b"2333" in bundle.read("differences.csv")
        for line in bundle.read("SHA256SUMS").decode().splitlines():
            digest, name = line.split("  ", 1)
            assert sha256(bundle.read(name)).hexdigest() == digest
    with pytest.raises(FileExistsError):
        review_package.pack(folders, target)
    with pytest.raises(ValueError, match="outside"):
        review_package.pack(folders, folders[0] / "out.zip")


def test_dimensioned_sheet_uses_dxf_frame(tmp_path):
    import ezdxf
    from xml.etree import ElementTree
    from quiver.drawings import sheet
    source = tmp_path / "test.dxf"
    target = tmp_path / "test.svg"
    doc = ezdxf.new(units=ezdxf.units.MM)
    doc.modelspace().add_circle((20, 15), 2)
    doc.saveas(source)
    row = dict(material="A&B", x_mm=4, y_mm=4, z_mm=2, qty=3)
    assert sheet(source, target, row) == [(4, 20, 15)]
    assert "A&B" in "".join(ElementTree.parse(target).getroot().itertext())
    with pytest.raises(ValueError, match="extents"):
        sheet(source, target, dict(row, x_mm=5))


def test_battery_jumper_value_follows_selected_symbol():
    import re
    folder = REPO_ROOT / "src/pcb/battery_pcb"
    for suffix in ["sch", "pcb"]:
        data = (folder / f"Front_PCB.kicad_{suffix}").read_text()
        match = re.search(r'\(property "Reference" "JP3".{0,500}?\(property "Value" "([^"]+)"', data, re.S)
        assert match[1] == "SolderJumper_2_Bridged"
        prefix = data[:match.start()].split("\n\t(")[-1]
        assert ("Jumper:SolderJumper_2_Bridged" if suffix == "sch" else "Bridged2Bar") in prefix
