"""CAD for the spray unit, positioned on the aircraft's belly port.

    python -m quiver.attachments.designs.spray_unit.assembly --export build/spray-unit
"""

import argparse
import json
import re
from pathlib import Path

from build123d import (
    Align, Axis, Box, Color, Compound, Cylinder, Location, Mode, Part, Plane, Rot,
    BuildPart, BuildSketch, Locations, Polyline, Circle, SlotOverall, Rectangle, RectangleRounded,
    BuildLine, make_face, extrude, export_step, export_stl, ExportDXF, Unit, fillet,
)

from quiver.attachments.designs.spray_unit.design import BOUGHT_KG, DESIGN
from quiver.common import ALUMINUM, CARBON_FIBER, PCB_GREEN, PETG, load_step

_DIR = Path(__file__).parent
_PUMP = Color(0.15, 0.15, 0.17)
_CAN = Color(0.92, 0.94, 0.9, 0.6)
_CLIP_38 = [(sx * 19, sy * 19) for sx in (-1, 1) for sy in (-1, 1)]
_CLIP_13 = [(sx * 6.5, sy * 10.5) for sx in (-1, 1) for sy in (-1, 1)]
_FEET = [(sx * 110, sy) for sx in (-1, 1) for sy in (-70, 46)]
_PCB_HOLES = [(42.7, 56.8), (83.8, 57.0), (4.0, 4.0), (83.8, 4.0)]  # from the lower left corner of src/pcb/spray_pcb
DENSITY = {"aluminium": 2.70, "carbon": 1.55, "petg": 1.27}


def _name(part, label, color):
    part.label, part.color = label, color
    return part


def _box(x, y, z, at=(0, 0, 0)):
    return Location(at) * Box(x, y, z)


def _socket_holes(d):
    """Two M4 screws per post socket, along Y."""
    return [(sx * d.post_x, d.can_centre_y + sy * 16) for sx in (-1, 1) for sy in (-1, 1)]


def _strap_slots(d):
    y = d.can_y / 2 + 4
    return [(sx * d.strap_x, d.can_centre_y + sy * y) for sx in (-1, 1) for sy in (-1, 1)]


def deck_sketch(d=DESIGN):
    """Flat pattern of the deck, seen from above."""
    x, t = d.deck_x / 2, d.tongue_x / 2
    with BuildSketch() as s:
        with BuildLine():
            Polyline((-x, d.deck_front), (x, d.deck_front), (x, d.deck_rear), (t, d.deck_rear),
                     (t, d.tongue_rear), (-t, d.tongue_rear), (-t, d.deck_rear), (-x, d.deck_rear), close=True)
        make_face()
        fillet(s.vertices(), 6)
        cut = Mode.SUBTRACT
        with Locations(*_CLIP_38, *_CLIP_13):
            Circle(1.7, mode=cut)
        with Locations(*_socket_holes(d)):
            Circle(2.2, mode=cut)
        with Locations(*_FEET):
            Circle(2.7, mode=cut)
        with Locations(*_strap_slots(d)):
            SlotOverall(d.strap_w + 3, 4, mode=cut)
        # pump clamp bands, control box screws, safety tether
        with Locations(*[(sx * 40, sy) for sx in (-1, 1) for sy in (d.pump_centre_y - 41, d.pump_centre_y + 41)]):
            SlotOverall(14, 3.5, mode=cut)
        with Locations(*[(sx * 54, sy) for sx in (-1, 1) for sy in (d.box_centre_y - 28, d.box_centre_y + 28)]):
            Circle(1.7, mode=cut)
        with Locations(*[(sx * 30, d.can_centre_y + sy * (d.can_y / 2 + 10)) for sx in (-1, 1) for sy in (-1, 1)]):
            Circle(1.7, mode=cut)
        with Locations((-60, 0), (60, 0)):
            Circle(3.3, mode=cut)
        # lightening
        with Locations(*[(sx * 95, sy) for sx in (-1, 1) for sy in (-46, 22)]):
            RectangleRounded(26, 34, 5, mode=cut)
        with Locations((0, 44), (0, -56)):
            RectangleRounded(70, 20, 5, mode=cut)
    return s.sketch


def deck(d=DESIGN):
    part = extrude(deck_sketch(d), d.deck_t)
    return _name(Location((0, 0, d.deck_bottom)) * part, "5101-deck", ALUMINUM)


def _split_clamp(length, width, height, bore, screw, axis_z):
    """Block with a bore along Z and a saw cut, so a screw across it grips the tube."""
    block = _box(length, width, height)
    block -= Cylinder(bore / 2, height * 2)
    block -= _box(length, 1.6, height * 2, (length / 2, 0, 0))
    block -= Location((length / 2 - 6, 0, axis_z)) * Rot(90, 0, 0) * Cylinder(screw / 2, width * 2)
    return block


def post_socket(side, d=DESIGN):
    """Printed clamp holding a post under the deck. Its inner face also stops the can."""
    inner = d.can_x / 2 + 1
    width_x = 2 * (d.post_x - inner)
    body = _split_clamp(width_x, 30, 34, d.tube_od + 0.3, 4.3, -6)
    body += _box(width_x, 44, 6, (0, 0, 14))
    body -= Cylinder((d.tube_od + 0.3) / 2, 100)
    for y in (-16, 16):
        body -= Location((0, y, 14)) * Cylinder(2.2, 20)
    turned = body if side > 0 else Rot(0, 0, 180) * body
    return _name(Location((side * d.post_x, d.can_centre_y, d.deck_bottom - 17)) * turned,
                 f"5102-post_socket_{'right' if side > 0 else 'left'}", PETG)


def boom_clamp(side, d=DESIGN):
    """Printed tee joining a post to the boom, with one clamp screw for each tube."""
    od = d.tube_od + 0.3
    body = _box(34, 30, 30, (0, 0, 9)) + _box(44, 30, 26, (0, 0, -2))
    body -= Location((0, 0, 20)) * Cylinder(od / 2, 24)  # post, 12 mm above the boom
    body -= Rot(0, 90, 0) * Cylinder(od / 2, 100)  # boom
    body -= _box(100, 1.6, 20, (0, 0, -12))
    body -= _box(20, 1.6, 20, (12, 0, 20))
    for x in (-18, 18):
        body -= Location((x, 0, -11.5)) * Rot(90, 0, 0) * Cylinder(1.7, 60)
    body -= Location((13, 0, 18)) * Rot(90, 0, 0) * Cylinder(1.7, 60)
    return _name(Location((side * d.post_x, d.can_centre_y, d.boom_z)) * body,
                 f"5103-boom_clamp_{'right' if side > 0 else 'left'}", PETG)


def _tube(d, length):
    return Cylinder(d.tube_od / 2, length) - Cylinder(d.tube_id / 2, length + 1)


def post(side, d=DESIGN):
    bottom, top = d.boom_z + d.tube_od / 2 + 1, d.deck_bottom - 0.5
    return _name(Location((side * d.post_x, d.can_centre_y, (top + bottom) / 2)) * _tube(d, top - bottom),
                 f"5104-post_{'right' if side > 0 else 'left'}", CARBON_FIBER)


def boom(d=DESIGN):
    return _name(Location((0, d.can_centre_y, d.boom_z)) * Rot(0, 90, 0) * _tube(d, d.boom_len),
                 "5105-boom", CARBON_FIBER)


def can_guide(side, d=DESIGN):
    """Printed angle under the deck, front and rear, that stops the can sliding along the aircraft."""
    y = d.can_y / 2 + 1
    body = _box(80, 3, 30, (0, side * (y + 1.5), -15)) + _box(80, 14, 4, (0, side * (y + 7), -2))
    for x in (-30, 30):
        body -= Location((x, side * (y + 9), 0)) * Cylinder(1.7, 20)
    return _name(Location((0, d.can_centre_y, d.deck_bottom)) * body,
                 f"5106-can_guide_{'front' if side > 0 else 'rear'}", PETG)


def foot(i, d=DESIGN, height=47.0):
    """Printed post that rests on the lower plate and takes rocking loads off the latch."""
    x, y = _FEET[i]
    body = Cylinder(9, height) - Cylinder(2.65, height + 2)
    return _name(Location((x, y, d.mount_z + height / 2)) * body, f"5107-foot_{i + 1}", PETG)


def control_box(d=DESIGN):
    """Printed box for the control board, on top of the deck behind the port."""
    w, inner, floor = 2.4, d.box_inner_z, 2.4
    ox, oy, h = d.pcb_x + 6 + 2 * w, d.pcb_y + 5 + 2 * w, inner + floor
    body = _box(ox, oy, h, (0, 0, h / 2)) - _box(ox - 2 * w, oy - 2 * w, h, (0, 0, h / 2 + floor))
    body += _box(118, 12, 3, (0, -28, 1.5)) + _box(118, 12, 3, (0, 28, 1.5))
    body -= _box(ox - 2 * w, oy - 2 * w, h, (0, 0, h / 2 + floor))
    for x in (-54, 54):
        for y in (-28, 28):
            body -= Location((x, y, 0)) * Cylinder(1.7, 20)
    for px, py in _PCB_HOLES:
        at = (px - d.pcb_x / 2, py - d.pcb_y / 2)
        body += Location((*at, floor + 3)) * (Cylinder(3.6, 6) - Cylinder(1.25, 6.1))
    for x in (-34, -12, 12, 34):  # four PG7 cable glands on the rear wall
        body -= Location((x, -oy / 2, floor + 14)) * Rot(90, 0, 0) * Cylinder(6.3, 10)
    return _name(Location((0, d.box_centre_y, d.mount_z)) * body, "5108-control_box", PETG)


def control_lid(d=DESIGN):
    w, h = 2.4, d.box_inner_z + 2.4
    ox, oy = d.pcb_x + 6 + 2 * w, d.pcb_y + 5 + 2 * w
    body = _box(ox, oy, 2.4, (0, 0, 1.2)) + _box(ox - 2 * w - 0.6, oy - 2 * w - 0.6, 3, (0, 0, -1.5))
    body -= _box(ox - 2 * w - 4.6, oy - 2 * w - 4.6, 3.1, (0, 0, -1.5))
    return _name(Location((0, d.box_centre_y, d.mount_z + h)) * body, "5109-control_lid", PETG)


def board(d=DESIGN):
    return _name(_box(d.pcb_x, d.pcb_y, 1.6, (0, d.box_centre_y, d.mount_z + 2.4 + 6 + 0.8)), "5301-control_board", PCB_GREEN)


def can(d=DESIGN):
    body = _box(d.can_x, d.can_y, d.can_z, (0, d.can_centre_y, d.can_top - d.can_z / 2))
    body = fillet(body.edges(), 12)
    return _name(body, "5202-jerrycan", _CAN)


def pump(d=DESIGN):
    return _name(_box(d.pump_x, d.pump_y, d.pump_z, (0, d.pump_centre_y, d.deck_bottom - 1 - d.pump_z / 2)), "5201-pump", _PUMP)


def nozzle(i, d=DESIGN):
    top = d.boom_z - d.tube_od / 2
    height = top - d.nozzle_tip_z
    return _name(Location((d.nozzle_x[i], d.can_centre_y, top - height / 2)) * Cylinder(12, height),
                 f"5203-nozzle_{i + 1}", Color(0.95, 0.45, 0.1))


def clip_plate(d=DESIGN):
    """Arrow's payload half of the quick release, face down on the deck."""
    plate = load_step(_DIR, "2112_attach_plate_payload_side")
    if plate is None:
        return None
    # The bolt face is at Y = -2.5 in the source file and the mating side faces +Y.
    return _name(Location((0.19, -3.74, d.mount_z + 2.5)) * Rot(90, 0, 0) * plate, "2112_attach_plate_payload_side", ALUMINUM)


def made_parts(d=DESIGN):
    """Parts to cut or print, with material."""
    yield deck(d), "aluminium"
    for side in (-1, 1):
        yield post_socket(side, d), "petg"
        yield boom_clamp(side, d), "petg"
        yield can_guide(side, d), "petg"
        yield post(side, d), "carbon"
    yield boom(d), "carbon"
    for i in range(4):
        yield foot(i, d), "petg"
    yield control_box(d), "petg"
    yield control_lid(d), "petg"


def bought_parts(d=DESIGN):
    return [p for p in (clip_plate(d), can(d), pump(d), board(d), *(nozzle(i, d) for i in range(4))) if p is not None]


def make_assembly():
    return Compound(children=[p for p, _ in made_parts()] + bought_parts(), label="Spray unit")


def mass_budget(d=DESIGN):
    """Dry mass by item in kg. Prints are counted as solid, which overestimates them."""
    rows = {}
    for part, material in made_parts(d):
        key = part.label[:4] + " " + re.sub(r"_(left|right|front|rear|\d)$", "", part.label[5:]).replace("_", " ")
        rows[key] = rows.get(key, 0) + part.volume * DENSITY[material] * 1e-6
    plate = clip_plate(d)
    if plate is not None:
        rows["2112 clip plate"] = sum(s.volume for s in plate.solids()) * DENSITY["aluminium"] * 1e-6
    rows.update({k: v for k, (v, _) in BOUGHT_KG.items()})
    return rows


def export(out: Path, d=DESIGN):
    out.mkdir(parents=True, exist_ok=True)
    done = set()
    for part, material in made_parts(d):
        key = part.label[:4]
        if key in done or material == "carbon":
            continue
        done.add(key)
        if material == "petg":
            local = Location(-part.bounding_box().center()) * part
            export_stl(local, str(out / f"{part.label}.stl"))
        else:
            dxf = ExportDXF(unit=Unit.MM)
            dxf.add_layer("cut")
            dxf.add_shape(deck_sketch(d), layer="cut")
            dxf.write(str(out / f"{part.label}.dxf"))
    export_step(make_assembly(), str(out / "spray_unit.step"))
    rows = mass_budget(d)
    (out / "mass.json").write_text(json.dumps({"dry_kg": round(sum(rows.values()), 3),
                                               "items_kg": {k: round(v, 3) for k, v in rows.items()}}, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path, help="write STEP, STL, DXF and mass files here")
    args = parser.parse_args()
    if args.export:
        export(args.export)
    rows = mass_budget()
    for k, v in rows.items():
        print(f"{v:7.3f} kg  {k}")
    print(f"{sum(rows.values()):7.3f} kg  dry, {sum(rows.values()) + DESIGN.tank_l:.2f} kg with {DESIGN.tank_l:g} L of water")
