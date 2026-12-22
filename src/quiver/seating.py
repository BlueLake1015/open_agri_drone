"""Opt-in registration of planar contacts left slightly offset by rounded CAD poses."""
from __future__ import annotations

from math import isclose

from build123d import GeomType

from quiver.common import place
from quiver.design import current

# (axis, mating coordinate, moving face area, face count). Units are mm and mm².
# Sign conventions use the world frame. Contact faces point in opposite directions.
HINGE = (1, 153.3, 285.955976, 2)
HUB = (2, 49.0, 1175.095112, 1)
RADAR_BACK = (1, 157.643484892508, 4875.014242, 1)
RADAR_BASE = (2, -125.0, 914.527823, 1)
SEATS = {"2420": [HINGE], "3112": [HUB], "3122": [HUB], "3290": [RADAR_BACK, RADAR_BASE]}
SUPPORTS = {"2411": [(1, 153.3, 17100.088062, 1)], "2412": [(1, 153.3, 1185.862108, 1)],
            "3111": [(2, 49.0, 617.322956, 1)],
            "2321": [(1, RADAR_BACK[1], 51.050881, 4), (2, -125.0, 50.265482, 3)]}


def face_level(faces, spec, sign):
    axis, target, area, count = spec
    levels = [tuple(f.center())[axis] for f in faces if f.geom_type == GeomType.PLANE
              and isclose(f.area, area, abs_tol=0.00001)
              and abs(tuple(f.normal_at())[axis]-sign) < 1e-10
              and abs(tuple(f.center())[axis]-target) <= 0.0001]
    if len(levels) != count or max(levels) - min(levels) > 1e-8:
        raise ValueError(f"unrecognized seating plane near {'XYZ'[axis]}={target}")
    return sum(levels)/count


def register(part, key):
    """Apply rigid translation only. Never change stock, offsets on other axes or tolerances."""
    design = current.get()
    if not design or not design.register_faces:
        return part
    faces = part.faces()
    delta = [0.0]*3
    for spec in SEATS[key]:
        delta[spec[0]] = spec[1] - face_level(faces, spec, -1)
    return place(part, tuple(delta))


def verify(parts):
    """Re-measure both sides, including the mirrored left hinge."""
    rows = []
    for key, specs in (SUPPORTS | SEATS).items():
        matches = [(name, part) for name, part in parts.items() if name[:4] == key]
        if len(matches) != {"2420": 2, "3111": 4, "3112": 2, "3122": 2}.get(key, 1):
            raise ValueError(f"incorrect mating component count for {key}")
        for name, part in matches:
            faces = part.faces()
            for spec in specs:
                axis, target, area, count = spec
                level = face_level(faces, spec, 1 if key in SUPPORTS else -1)
                if abs(level-target) > 1e-8:
                    raise ValueError(f"{name}: seat still offset")
                rows.append(dict(instance=name, axis="XYZ"[axis], faces=count, area_each_mm2=area,
                                 level_mm=round(level, 10), residual_mm=round(level-target, 12)))
    return rows


def hinge_axes(parts):
    """Match the two hinge hole patterns to the cap and enclosure in the XZ plane."""
    from math import hypot
    from OCP.BRepAdaptor import BRepAdaptor_Surface

    def holes(shape, radius):
        for face in shape.faces():
            if face.geom_type != GeomType.CYLINDER or not isclose(face.radius, radius, abs_tol=1e-6):
                continue
            cylinder = BRepAdaptor_Surface(face.wrapped).Cylinder()
            if abs(cylinder.Axis().Direction().Y()) > 0.999999 and face.center().Y > 140:
                point = cylinder.Location()
                yield point.X(), point.Z()

    supports = [(key, x, z) for key, part in parts.items() if key[:4] in ("2411", "2412")
                for x, z in holes(part, 2.0)]
    rows = []
    for key, part in sorted(parts.items()):
        if not key.startswith("2420"):
            continue
        centers = sorted(holes(part, 2.15))
        if len(centers) != 4:
            raise ValueError(f"{key}: expected four hinge bores")
        for x, z in centers:
            matches = [(i, name, hypot(x-u, z-v)) for i, (name, u, v) in enumerate(supports)
                       if hypot(x-u, z-v) < 0.0001]
            if len(matches) != 1:
                raise ValueError(f"{key}: missing or ambiguous support axis")
            index, name, error = matches[0]
            supports.pop(index)
            rows.append(dict(hinge=key, support=name, axis_x_mm=round(x, 7), axis_z_mm=round(z, 7),
                             hinge_bore_mm=4.3, support_bore_mm=4.0, axis_error_mm=round(error, 10)))
    if len(rows) != 8 or supports:
        raise ValueError("unexpected hinge or mounting pattern")
    return rows


def arm_sections(parts, edge=0):
    """Measure each overlap in local axial coordinates, without changing either part."""
    from math import atan2, degrees
    from build123d import Axis
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from quiver.board_fit import common_solids

    rows = []
    for name, part in sorted(parts.items()):
        if not name.startswith("1412"):
            continue
        motor = "3111_motor-" + name.rsplit("-", 1)[1]
        tube, = part.solids()
        hub, = parts[motor].solids()
        center = tube.center()
        angle = -degrees(atan2(center.Y, center.X))
        pieces = common_solids(tube.rotate(Axis.Z, angle), hub.rotate(Axis.Z, angle))
        if edge:
            stops = [f for f in hub.rotate(Axis.Z, angle).faces()
                     if f.geom_type == GeomType.PLANE and abs(f.normal_at().X+1)<1e-7
                     and abs(f.area-473.47538484481)<1e-5]
            if len(stops) != 1 or abs(stops[0].center().X-tube.rotate(Axis.Z, angle).bounding_box().max.X)>1e-6:
                raise ValueError("unexpected axial stop")
            rows.append(dict(tube=name, motor=motor, edge_mm=edge,
                             axial_stop_mm=round(stops[0].center().X, 8),
                             overlap_mm3=round(sum((v.volume for v in pieces), 0.0), 9)))
            continue
        if len(pieces) != 1:
            raise ValueError(f"{name}: expected one socket intersection")
        piece, = pieces
        faces = [f for f in piece.faces() if f.geom_type == GeomType.TORUS]
        if len(faces) != 1:
            raise ValueError(f"{name}: unexpected socket transition")
        torus = BRepAdaptor_Surface(faces[0].wrapped).Torus()
        box = piece.bounding_box()
        rows.append(dict(tube=name, motor=motor, axial_extent_mm=round(box.size.X, 7),
                         torus_major_mm=round(torus.MajorRadius(), 7),
                         torus_minor_mm=round(torus.MinorRadius(), 7),
                         overlap_mm3=round(piece.volume, 7)))
    if len(rows) != 4:
        raise ValueError("expected four tube contacts")
    return rows
