"""Fit, weight and hydraulic checks for the spray unit. Digital checks only."""

import importlib
import itertools

import pytest
from build123d import ShapeList

from quiver.attachments.designs.spray_unit import assembly as unit
from quiver.attachments.designs.spray_unit.design import (
    AIRCRAFT_20AH_KG, ALTIMETER_HALF_BEAM_DEG, DESIGN, MTOW_KG,
)

AIRCRAFT = [
    "quiver.airframe_structure.landing_gear.assembly",
    "quiver.airframe_structure.plates.assembly",
    "quiver.supporting_structure.attachment_interface.assembly",
    "quiver.equipment.peripheral.assembly",
]
SKID_TOP_Z, SKID_X, GROUND_Z = -512.9, (258.4, 288.4), -547.9


def _bounds(shape):
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    box = Bnd_Box()
    BRepBndLib.Add_s(shape.wrapped, box, True)
    return box.Get()


def _near(a, b):
    return all(a[i] < b[i + 3] and b[i] < a[i + 3] for i in range(3))


def _overlap(a, b):
    total = 0
    for s, t in itertools.product(a.solids(), b.solids()):
        if _near(_bounds(s), _bounds(t)):
            common = s.intersect(t)
            for piece in common if isinstance(common, (list, ShapeList)) else [common]:
                total += getattr(piece, "volume", 0) or 0
    return total


def _parts(node):
    for child in node.children:
        if (child.label or "")[:4].isdigit() or not child.children:
            yield child
        else:
            yield from _parts(child)


@pytest.fixture(scope="module")
def made():
    return [p for p, _ in unit.made_parts()]


@pytest.fixture(scope="module")
def everything(made):
    return made + unit.bought_parts()


def test_made_parts_are_single_valid_solids(made):
    for part in made:
        assert part.is_valid and len(part.solids()) == 1, part.label


def test_unit_does_not_overlap_itself(everything):
    clashes = {(a.label, b.label): round(_overlap(a, b), 1) for a, b in itertools.combinations(everything, 2)}
    assert not {k: v for k, v in clashes.items() if v > 1}


@pytest.mark.parametrize("module", AIRCRAFT)
def test_unit_clears_aircraft(module, everything):
    clashes = {}
    for theirs in _parts(importlib.import_module(module).make_assembly()):
        for ours in everything:
            volume = _overlap(ours, theirs)
            # The latch halves interlock. Their CAD shares about 20 mm³ when seated.
            if volume > (50 if ours.label.startswith("2112") else 1):
                clashes[ours.label, theirs.label] = round(volume, 1)
    assert not clashes


def test_plugs_fit_in_the_control_box():
    # A mated Micro-Fit plug needs about 18 mm above the board, plus the cable bend.
    lid = unit.control_lid().bounding_box().min.Z
    top_of_board = unit.board().bounding_box().max.Z
    assert lid - top_of_board >= 28
    assert -125.0 - unit.control_lid().bounding_box().max.Z >= 4  # lower plate above


def test_spray_misses_the_skids():
    reach = DESIGN.fan_reach(SKID_TOP_Z)
    for x in DESIGN.nozzle_x:
        near, far = abs(x) - reach, abs(x) + reach
        assert far < SKID_X[0] or near > SKID_X[1], x


def test_ground_clearance_and_altimeter_view():
    assert DESIGN.nozzle_tip_z - GROUND_Z >= 80
    assert DESIGN.altimeter_clear_angle() > ALTIMETER_HALF_BEAM_DEG


def test_takeoff_mass_with_full_tank():
    dry = sum(unit.mass_budget().values())
    assert dry < 2.5
    assert AIRCRAFT_20AH_KG + dry + DESIGN.tank_l * 1.0 < MTOW_KG


def test_nozzles_and_pump_stay_in_range():
    assert 1.5 <= DESIGN.nozzle_bar <= 5.0
    assert DESIGN.pump_bar < DESIGN.pump_max_bar


def test_every_part_is_in_the_parts_list(everything):
    from collections import Counter

    from quiver.bom import SPRAY_UNIT_FILES, load_bom
    items = load_bom(files=SPRAY_UNIT_FILES).by_id()
    for key, count in Counter(p.label[:4] for p in everything).items():
        # The payload half of the quick release has its own line.
        assert items["5207" if key == "2112" else key].qty >= count, key


def test_export(tmp_path):
    unit.export(tmp_path)
    names = {p.name[:4] for p in tmp_path.iterdir()}
    assert {"5101", "5102", "5103", "5106", "5107", "5108", "5109"} <= names
    assert (tmp_path / "spray_unit.step").stat().st_size > 100_000


def test_parts_list_file_is_current():
    from quiver.bom import SPRAY_UNIT_FILES, load_bom
    from quiver.bom.render import SPRAY_UNIT_CSV, render_csv
    assert SPRAY_UNIT_CSV.read_text() == render_csv(load_bom(files=SPRAY_UNIT_FILES))
