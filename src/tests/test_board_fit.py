"""PCB substrate matching and geometric interference regression checks."""
from math import pi

import pytest
from build123d import Box, Cylinder, Pos

from quiver.board_fit import common_volume, compare_body, overlaps, select_body, substrate_face


def drilled(x):
    return (Box(20, 12, 1.5) - Pos(x, 0, 0) * Cylinder(1, 4)).solids()[0]


def test_equal_volume_cannot_hide_a_moved_hole():
    a, b = drilled(-3), drilled(3)
    assert compare_body(a, a)["status"] == "match"
    result = compare_body(a, b)
    assert result["status"] == "mismatch"
    assert result["max_bound_delta_mm"] == 0
    assert result["layout_openings"] == result["model_openings"] == 1
    assert result["excess_mm3"] == result["missing_mm3"] == pytest.approx(1.5 * pi)


def test_datum_and_thickness_changes_are_reported():
    a = Box(20, 12, 1.5)
    moved = a.translate((0, 0.1, 0))
    assert compare_body(a, moved)["status"] == "mismatch"
    assert compare_body(a, Box(20, 12, 1))["status"] == "mismatch"
    assert select_body([Box(1, 2, 1), moved], a) is moved
    for solids in ([], [a, moved]):
        with pytest.raises(ValueError, match="expected one substrate"):
            select_body(solids, a)
    with pytest.raises(ValueError, match="constant section"):
        substrate_face((a - Pos(0, 0, 1) * Cylinder(2, 1)).solids()[0])


def test_touching_faces_are_not_solid_overlap():
    a = Box(10, 10, 2)
    for dz, volume in [(2.1, 0), (2, 0), (1.9, 10)]:
        b = a.translate((0, 0, dz))
        assert common_volume(a, b) == pytest.approx(volume)
        if volume:
            assert overlaps(a.bounding_box(), b.bounding_box())


def test_interface_candidate_compares_all_supports(tmp_path):
    from quiver.board_fit import check_mounts
    from quiver.design import use_design
    from quiver.variant import build_models, resolve, profile_path

    design, _ = build_models(resolve(profile_path("interface-v14")), tmp_path)
    with use_design(design):
        checks = check_mounts()
    assert len({(row["site"], row["support_index"]) for row in checks}) == 18
    assert {row["board_solids"] for row in checks} == {12}
    assert {row["status"] for row in checks} == {"clear"}
    offsets = [row for row in checks if row["max_hole_offset_mm"] != ""]
    assert len(offsets) == 3
    assert not any(row["misaligned"] for row in offsets)


def test_reference_model_is_still_separate():
    from quiver.board_fit import attachment_boards, hole_error, mounts
    plate = mounts().children[1]
    site, board = next(attachment_boards())
    assert site == "right"
    assert len(board.solids()) == 25
    assert hole_error(board, plate, site) == pytest.approx(0.88213, abs=1e-5)
    solids = [(s, s.bounding_box()) for s in plate.solids()]
    components = [(s, s.bounding_box()) for s in board.solids()]
    assert sum(common_volume(a, b) for a, ab in components for b, bb in solids
               if overlaps(ab, bb)) == pytest.approx(21.382659)
