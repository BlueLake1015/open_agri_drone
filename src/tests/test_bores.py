"""Checks of cylindrical feature editing on reference parts and a synthetic block."""
from math import pi

import pytest
import yaml
from build123d import Box, Cylinder, import_brep

from quiver.bores import groups, resize
from quiver.design import use_design
from quiver.variant import build_models, resolve


@pytest.mark.parametrize("diameter", [3.5, 4.5])
def test_bore_diameter_preserves_axis_depth_and_other_hole(diameter):
    block = Box(24, 12, 4) - Cylinder(2, 6) - Cylinder(1, 6).translate((8, 0, 0))
    assert set(groups(block)) == {"Z/4/4", "Z/2/4"}
    result = resize(block, {"Z/4/4": diameter})
    assert result.volume == pytest.approx(block.volume + pi * (4 - diameter ** 2 / 4) * 4)
    assert set(groups(result)) == {f"Z/{diameter}/4", "Z/2/4"}


@pytest.mark.parametrize("changes", [
    {"Z/0/4": 3}, {"Z/4/4": -1}, {"Z/4/4": True}, {"Z/4/4": float("nan")}, {"Z/4/4": 11},
])
def test_rejects_bad_diameter_unknown_group_and_opening_into_edge(changes):
    block = Box(10, 20, 4) - Cylinder(2, 6)
    with pytest.raises(ValueError):
        resize(block, changes)


def test_profile_uses_reopened_mount_for_mesh_and_assembly(tmp_path):
    from quiver.supporting_structure.equipment_mount.assembly import make_assembly
    settings = {"bore_diameters_mm": {"2341": {"Z/3.2/6": 3.3}}}
    (tmp_path / "profile.yaml").write_text(yaml.safe_dump(settings))
    variant = resolve(tmp_path)
    design, resized = build_models(variant, tmp_path)
    path, _ = resized["2341"]
    assert path in design.steps.values()
    assert len(groups(import_brep(path))["Z/3.3/6"]) == 4
    with use_design(design):
        part, = [c for c in make_assembly().children if c.label.startswith("2341_")]
        assert len(groups(part)["Z/3.3/6"]) == 4
    assert "Bore review" in variant.bom.by_id()["2341"].notes


def test_profile_rejects_unavailable_part(tmp_path):
    (tmp_path / "profile.yaml").write_text("bore_diameters_mm: {'2333': {'Z/3.2/5.09': 3.3}}")
    with pytest.raises(ValueError, match="inactive"):
        resolve(tmp_path)
