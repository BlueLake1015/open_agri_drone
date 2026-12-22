"""Planar PT3 sketches and attachment spacer geometry."""
from __future__ import annotations

import json
from hashlib import sha256
from math import isclose, isfinite
from pathlib import Path

from build123d import Axis, Edge, Face, GeomType, Keep, Plane, Solid, Wire, export_step, import_step

from quiver.design import FRAME_BEAMS
from quiver.part_review import single_body

# Sign of the fixed mating face. Thickness grows away from that face.
EXTRUSIONS = {"3324": ("-Z",), "2111": ("+X",), "1111": ("-Z",), "1112": ("+Z",), "1113": ("+Z",)}
SIDES = ("-X", "+X", "-Z", "+Z")


def coordinates(side, point):
    x, y, z = (round(value, 9) for value in point)
    return [y, z] if side.endswith("X") else [x, y]


def path_data(side, wire):
    """Unordered edges. Two points define a line, three define a circular arc."""
    result = []
    for edge in wire.edges():
        if edge.geom_type == GeomType.LINE:
            params = (0, 1)
        elif edge.geom_type == GeomType.CIRCLE and not edge.is_closed:
            params = (0, 0.5, 1)
        else:
            raise ValueError(f"{side}: expected a line or an arc")
        result.append([coordinates(side, edge @ t) for t in params])
    return result


def outline(body, side):
    axis = Axis.X if side.endswith("X") else Axis.Z
    extreme = body.bounding_box().max if side.startswith("+") else body.bounding_box().min
    level = axis.direction.dot(extreme)
    faces = [f for f in body.faces() if f.geom_type == GeomType.PLANE
             and abs(f.normal_at().dot(axis.direction)) > 0.999999
             and abs(f.center().dot(axis.direction) - level) < 1e-6]
    if len(faces) != 1:
        raise ValueError(f"{side}: expected one planar outer face")
    face, = faces
    holes, cutouts = [], []
    for wire in face.inner_wires():
        edges = wire.edges()
        if len(edges) == 1 and edges[0].geom_type == GeomType.CIRCLE and edges[0].is_closed:
            edge = edges[0]
            holes.append([*coordinates(side, edge.arc_center), round(edge.radius * 2, 9)])
        else:
            cutouts.append(path_data(side, wire))
    return dict(level=round(level, 9), outline=path_data(side, face.outer_wire()),
                holes=sorted(holes), cutouts=cutouts)


def extract(key, source):
    body = single_body(import_step(source))
    return {side: outline(body, side) for side in EXTRUSIONS.get(key, SIDES)}


def number(n):
    if type(n) not in (float, int) or not isfinite(n):
        raise ValueError("expected finite sketch coordinate")
    return n


def sketch_face(side, data):
    if not isinstance(data, dict) or set(data) != {"level", "outline", "holes", "cutouts"}:
        raise ValueError(f"{side}: invalid sketch keys")
    level = number(data["level"])
    x_face = side.endswith("X")

    def point(pair):
        u, v = map(number, pair)
        return (level, u, v) if x_face else (u, v, level)

    def wire(segments):
        edges = []
        for segment in segments:
            points = [point(pair) for pair in segment]
            if len(points) == 2:
                edges.append(Edge.make_line(*points))
            elif len(points) == 3:
                edges.append(Edge.make_three_point_arc(*points))
            else:
                raise ValueError("expected two line endpoints or three arc points")
        wires = Wire.combine(edges, tol=1e-6)
        if len(wires) != 1 or not wires[0].is_closed:
            raise ValueError(f"{side}: disconnected or open loop")
        return wires[0]

    outer = wire(data["outline"])
    inner = [wire(loop) for loop in data["cutouts"]]
    for u, v, diameter in data["holes"]:
        if number(diameter) <= 0:
            raise ValueError("hole diameters must be positive")
        plane = Plane(point((u, v)), z_dir=(1, 0, 0) if x_face else (0, 0, 1))
        inner.append(Wire.make_circle(diameter / 2, plane))
    face = Face(outer, inner)
    if not face.is_valid or len(face.inner_wires()) != len(inner):
        raise ValueError(f"{side}: invalid outline or cutouts")
    return face


def rebuild(key, sketches, thickness):
    """Rebuild from lines, arcs and circles alone. The stock grows inward."""
    sides = EXTRUSIONS.get(key, SIDES)
    if key not in EXTRUSIONS and key not in FRAME_BEAMS:
        raise ValueError(f"unknown frame item {key}")
    if not isinstance(sketches, dict) or set(sketches) != set(sides) or number(thickness) <= 0:
        raise ValueError(f"{key}: check wall thickness and sketch sides")
    if key == "2111" and number(sketches["+X"]["level"]) != -150:
        raise ValueError("2111: keep the side wall datum at X = -150 mm")
    if key in FRAME_BEAMS:
        for axis in ("X", "Z"):
            span = number(sketches["+" + axis]["level"]) - number(sketches["-" + axis]["level"])
            if 2 * thickness >= span:
                raise ValueError(f"{key}: wall thickness leaves no bore")
    walls = []
    for side in sides:
        face = sketch_face(side, sketches[side])
        direction = Axis.X.direction if side.endswith("X") else Axis.Z.direction
        offset = -thickness if side.startswith("+") else thickness
        walls.append(Solid.extrude(face, direction * offset))
    body = walls[0] if len(walls) == 1 else walls[0].fuse(*walls[1:]).clean()
    return single_body(body)


def export_model(key: str, data: dict, thickness: float, target: Path):
    body = rebuild(key, data, thickness)
    if not export_step(body, target):
        raise ValueError(f"{key}: STEP export failed")
    reread = single_body(import_step(target))
    if (not isclose(body.volume, reread.volume, rel_tol=1e-6)
            or not isclose(body.area, reread.area, rel_tol=1e-6)):
        raise ValueError(f"{key}: STEP volume or surface area changed on reimport")


def save_sketch(path, data):
    """Keep coordinates together and place each hole or edge on its own line."""
    import re
    content = json.dumps(data, indent=2, allow_nan=False)
    content = re.sub(r"\[\s*([-0-9.e+]+),\s*([-0-9.e+]+)(?:,\s*([-0-9.e+]+))?\s*\]",
                     lambda m: json.dumps([float(x) for x in m.groups() if x]), content)
    content = re.sub(r"\[\s*(\[[^\[\]]+\]),\s*(\[[^\[\]]+\])(?:,\s*(\[[^\[\]]+\]))?\s*\]",
                     lambda m: "[" + ", ".join(x for x in m.groups() if x) + "]", content)
    if json.loads(content) != data:
        raise ValueError(f"{path}: sketch formatting changed coordinates")
    path.write_text(content + "\n", encoding="utf-8")


def face_drawings(directory, key, sketches):
    """Separate face views in positive coordinate order, never unfolded stock."""
    from build123d import ExportDXF
    from quiver.part_review import check_dxf

    directory.mkdir(exist_ok=True)
    for side, data in sketches.items():
        face = sketch_face(side, data)
        plane = Plane.YZ if side.endswith("X") else Plane.XY
        flat = plane.to_local_coords(face).translate((0, 0, -data["level"]))
        target = directory / f"{key}_{side}.dxf"
        drawing = ExportDXF()
        drawing.add_shape(flat)
        drawing.write(str(target))
        check_dxf(target, flat)


def bottom_spacer(source, depth, target):
    """Resize the straight end of 2131 while retaining the molded wiring notch."""
    if sha256(source.read_bytes()).hexdigest() != "b9404f3d3dad5b634efbe39b9164d19c0b86b1b7f99141b55dda81b8a465fd74":
        raise ValueError("2131: inspect the wiring notch on the changed source first")
    if number(depth) <= 9.3:
        raise ValueError("2131: depth intersects the wiring notch")
    body = single_body(import_step(source))
    face = body.faces().sort_by(Axis.Z)[0]
    offset = 30 - depth
    if offset > 0:
        result = single_body(body.split(Plane.XY.offset(-125 - depth), keep=Keep.TOP))
    elif offset < 0:
        result = single_body(body.fuse(Solid.extrude(face, (0, 0, offset))).clean())
    else:
        result = body
    if not export_step(result, target):
        raise ValueError("2131: could not export STEP")
    reread = single_body(import_step(target))
    for part in (result, reread):
        box = part.bounding_box()
        if (abs(box.max.Z + 125) > 1e-5 or abs(box.size.Z - depth) > 1e-5
                or not isclose(part.volume, body.volume - face.area * offset, abs_tol=0.005)
                or len(part.faces().sort_by(Axis.Z)[0].inner_wires()) != 5):
            raise ValueError("2131: unexpected change to notch, axial depth or openings")
