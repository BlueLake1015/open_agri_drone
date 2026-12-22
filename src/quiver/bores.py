"""Inspect and resize groups of straight cylindrical bores in PT3 review models."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from math import isclose, isfinite, pi

from build123d import CenterOf, Compound, GeomType, Plane, SkipClean, Solid, Vector, export_brep, import_brep, import_step

from quiver.part_review import printable_body, single_body


@dataclass(frozen=True)
class Bore:
    start: Vector
    end: Vector
    radius: float
    axis: str

    @property
    def length(self):
        return (self.end - self.start).length

    @property
    def key(self):
        return f"{self.axis}/{2 * self.radius:.6g}/{self.length:.6g}"

    def cylinder(self, diameter):
        return Solid.make_cylinder(diameter / 2, self.length,
                                   Plane(self.start, z_dir=self.end - self.start))


def groups(body):
    """Only complete inward-facing cylinders bounded by two circular rims."""
    result = defaultdict(list)
    for face in body.faces():
        if face.geom_type != GeomType.CYLINDER:
            continue
        if (face.center() - face.center(CenterOf.MASS)).dot(face.normal_at()) >= 0:
            continue
        rims = [edge.arc_center for edge in face.edges()
                if edge.geom_type == GeomType.CIRCLE and edge.is_closed]
        if len(rims) != 2:
            continue
        vector = (rims[1] - rims[0]).normalized()
        for index, value in enumerate(vector):
            if abs(abs(value) - 1) < 1e-10:
                start, end = rims if value > 0 else reversed(rims)
                bore = Bore(start, end, face.radius, "XYZ"[index])
                if isclose(face.area, 2 * pi * bore.radius * bore.length, rel_tol=1e-7):
                    result[bore.key].append(bore)
                break
    return dict(result)


def settings(value):
    """Accept an original diameter override or a pattern translation in the two transverse axes."""
    if isinstance(value, dict):
        if set(value) != {"diameter", "offset"}:
            raise ValueError("specify both diameter and offset")
        diameter, offset = value["diameter"], value["offset"]
        if (not isinstance(offset, list) or len(offset) != 2 or
                any(type(x) not in (int, float) or not isfinite(x) for x in offset)):
            raise ValueError("expected two finite transverse offsets")
    else:
        diameter, offset = value, [0, 0]
    if type(diameter) not in (int, float) or not isfinite(diameter) or diameter <= 0:
        raise ValueError("expected a positive diameter")
    return diameter, offset


def destination(bore, value):
    diameter, offset = settings(value)
    transverse = iter(offset)
    delta = Vector(*(0 if axis == bore.axis else next(transverse) for axis in "XYZ"))
    return Bore(bore.start + delta, bore.end + delta, bore.radius, bore.axis), diameter


def resize(body, changes):
    """Preserve both rim planes and check every requested axis and diameter."""
    available = groups(body)
    original_volume = body.volume
    expected_delta = 0.0
    fill, tools = [], []
    for key, value in changes.items():
        if key not in available:
            raise ValueError(f"unknown bore group {key!r}. Available groups: {sorted(available)}")
        for bore in available[key]:
            updated, diameter = destination(bore, value)
            moved = (bore.start - updated.start).length > 1e-7
            expected_delta += pi * (bore.radius ** 2 - (diameter / 2) ** 2) * bore.length
            if moved or diameter < bore.radius * 2 - 1e-7:
                fill.append(bore.cylinder(bore.radius * 2))
            if moved or abs(diameter - bore.radius * 2) > 1e-7:
                tools.append(updated.cylinder(diameter))
    if fill:
        body = single_body(body.fuse(*fill))
    if tools:
        body = single_body(body.cut(*tools))
    if not isclose(body.volume - original_volume, expected_delta, rel_tol=0.005, abs_tol=0.005):
        raise ValueError("unexpected material change around a bore")
    verify_rims(body, expected_rims(available, changes))
    return body


def expected_rims(available, changes):
    return [destination(bore, changes.get(key, 2 * bore.radius))
            for key, bores in available.items() for bore in bores]


def verify_rims(body, requested):
    candidates = [b for bores in groups(body).values() for b in bores]
    if len(candidates) != len(requested):
        raise ValueError("number of complete bores changed")
    for old, diameter in requested:
        for i, new in enumerate(candidates):
            if ((old.start - new.start).length < 1e-5 and (old.end - new.end).length < 1e-5
                    and abs(2 * new.radius - diameter) < 1e-5):
                candidates.pop(i)
                break
        else:
            raise ValueError(f"{old.key}: changed or missing circular rim")


def export_bores(key, source, changes, target):
    """Keep the original assembly hardware separate from the printable solid."""
    shape = import_step(source)
    body = printable_body(key, shape, sha256(source.read_bytes()).hexdigest(), target.parent)
    requested = expected_rims(groups(body), changes)
    # Automatic face merging invalidates 2313 and rejoins the split 2321
    # cone seam. On the repaired cap it also perturbs the measured volume.
    # Retain original faces and still verify the cut and rims.
    if key in {"2313", "2321", "2412"}:
        with SkipClean():
            result = resize(body, changes)
    else:
        result = resize(body, changes)
    if not export_brep(result, target):
        raise ValueError(f"{target}: BREP export failed")
    reread = single_body(import_brep(target))
    verify_rims(reread, requested)
    if not isclose(result.volume, reread.volume, rel_tol=1e-8):
        raise ValueError(f"{target}: volume changed on BREP reimport")
    if len(shape.solids()) == 1:
        return target
    # 2311 is supplied as a compound with 33 additional hardware solids.
    hardware = [child for child in shape.children if child.label != "SOLID"]
    assembly = Compound([reread, *hardware])
    assembled = target.with_name(target.stem + "_assembly.brep")
    if not export_brep(assembly, assembled):
        raise ValueError(f"{key}: assembly BREP export failed")
    check = import_brep(assembled)
    if not check.is_valid or len(check.solids()) != len(shape.solids()):
        raise ValueError(f"{key}: invalid assembly or changed hardware count")
    return assembled
