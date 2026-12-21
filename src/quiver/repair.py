"""Revision-specific, opt-in vendor geometry repairs for static CAD review."""
from __future__ import annotations

import csv
from hashlib import sha256
from math import isclose
from pathlib import Path

from build123d import Compound, Edge, Face, GeomType, Keep, Plane, Solid, Wire, import_step
from OCP.BRep import BRep_Tool
from OCP.BRepBuilderAPI import BRepBuilderAPI_Sewing
from OCP.BinTools import BinTools

from quiver.board_fit import common_volume
from quiver.common import _flatten

ROOT = Path(__file__).parent / "equipment"
SOURCES = {
    "3210": ("peripheral", "b5741407af8a5c8276affe02e32a33b3c7d6c6e95d6f2ec30386b648a85a2813"),
    "3220": ("peripheral", "bcccf86d4267c7082a00079545259272460a1c84712e594aceb3f34dfea68376"),
    "3410": ("battery", "91405adc527e0806fd0a9f979a7c80fe94712e9a233ee790d70e709a7e14a568"),
}


def sew(faces, free_count):
    builder = BRepBuilderAPI_Sewing(1e-5)
    for face in faces:
        builder.Add(face.wrapped)
    builder.Perform()
    if builder.NbMultipleEdges() or builder.NbDeletedFaces() or builder.NbFreeEdges() != free_count:
        raise ValueError("unexpected shell topology during repair")
    result = Compound(builder.SewedShape())
    return result, [Edge(builder.FreeEdge(i + 1)) for i in range(free_count)]


def battery(solids):
    # The collapsed, three-face fragment is duplicated on the main body.
    fragment, main = solids[17:19]
    if len(solids) != 22 or len(fragment.faces()) != 3 or abs(fragment.volume) > 1e-10:
        raise ValueError("unexpected 3410 fragment")
    faces = main.faces()
    broken = [f for f in faces if not f.is_valid]
    if (len(broken) != 2 or {f.geom_type for f in broken} != {GeomType.BSPLINE, GeomType.PLANE}
            or sum(f.area for f in broken) > 0.08):
        raise ValueError("unexpected 3410 surface defects")
    spline, = [f for f in broken if f.geom_type == GeomType.BSPLINE]
    shape, edges = sew([f for f in faces if f not in broken] +
                       [Face.make_surface(spline.outer_wire())], 3)
    boundary, = Wire.combine(edges, tol=1e-6)
    if not boundary.is_closed or boundary.length > 0.01:
        raise ValueError("3410 opening exceeds repair limit")
    patch = Face(boundary)
    if not patch.is_valid or not 0 < patch.area < 1e-5:
        raise ValueError("3410 patch exceeds repair limit")
    result, _ = sew([*shape.faces(), patch], 0)
    shell, = result.shells()
    return [*solids[:17], Solid(shell), *solids[19:]]


def lidar(solids):
    # Replace the damaged cylindrical patch along its original outer rim.
    # A two-edge sliver is detached from the closed shell after sewing.
    faces = solids[-1].faces()
    bad, = [f for f in faces if not f.is_valid]
    if len(solids) != 25 or bad.geom_type != GeomType.CYLINDER or len(bad.wires()) != 2:
        raise ValueError("unexpected 3210 defect")
    patch = Face.make_surface(bad.outer_wire())
    if not patch.is_valid or abs(patch.area - bad.area) > 0.003:
        raise ValueError("3210 replacement area changed")
    result, free = sew([patch if f == bad else f for f in faces], 2)
    shell, = result.shells()
    if len(shell.faces()) != 698 or sum(e.length for e in free) > 0.004:
        raise ValueError("unexpected 3210 shell")
    return [*solids[:-1], Solid(shell)]


def radar(solids):
    # Preserve the voids by partitioning the housing, without moving either half.
    body, = solids
    sections = body.split(Plane.YZ.offset(45), keep=Keep.BOTH)
    halves = [s for section in sections for s in section.solids()]
    if len(halves) != 2 or common_volume(*halves) > 1e-6:
        raise ValueError("3220 partition failed")
    return halves


def validate(shape, count):
    solids = shape.solids()
    if (len(solids) != count or not shape.is_valid or any(s.volume <= 0 for s in solids)
            or not all(BRep_Tool.IsClosed_s(sh.wrapped) for sh in shape.shells())):
        raise ValueError("repair needs valid closed solids")
    return sum(s.volume for s in solids)


def rebuild(key, source, target):
    from quiver.common import read_binary
    digest = sha256(source.read_bytes()).hexdigest()
    if digest != SOURCES[key][1]:
        raise ValueError(f"{key}: changed vendor model requires independent review")
    original = _flatten(import_step(source))
    solids = original.solids()
    before = sum(s.volume for s in solids)
    repaired = {"3410": battery, "3210": lidar, "3220": radar}[key](solids)
    model = Compound(repaired)
    after = validate(model, len(repaired))
    if not isclose(after, before, abs_tol=0.06, rel_tol=0):
        raise ValueError(f"{key}: excessive volume change")
    if not BinTools.Write_s(model.wrapped, str(target)):
        raise ValueError(f"{key}: binary export failed")
    check = _flatten(read_binary(target))
    reread = validate(check, len(repaired))
    if not isclose(reread, after, rel_tol=1e-10):
        raise ValueError(f"{key}: binary round trip changed volume")
    a, b = original.bounding_box(), check.bounding_box()
    if max((a.min - b.min).length, (a.max - b.max).length) > 0.001:
        raise ValueError(f"{key}: changed overall dimensions")
    return [key, len(solids), len(repaired), round(before, 6), round(reread, 6), digest]


def generate(keys, directory, steps):
    directory.mkdir(exist_ok=True)
    with (directory / "repairs.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["id", "solids_before", "solids_after", "before_mm3", "after_mm3",
                         "source_sha256"])
        for key in keys:
            source, = (ROOT / SOURCES[key][0] / "steps/vendor").glob(f"{key}_*.step")
            target = directory / source.with_suffix(".binbrep").name
            print(f"Reviewing {source.name}", flush=True)
            writer.writerow(rebuild(key, source, target))
            steps[source] = target
