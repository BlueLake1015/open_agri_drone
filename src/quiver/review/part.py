"""Generate nominal, unqualified review geometry from the Dev-Kit BOM."""
from __future__ import annotations

import argparse
import csv
from hashlib import sha256
from math import isclose, pi
from pathlib import Path
from tempfile import TemporaryDirectory

import ezdxf
from ezdxf import bbox, edgeminer, edgesmith
import numpy as np
from build123d import Axis, ExportDXF, GeomType, Keep, Plane, Shell, Solid, export_step, export_stl, import_brep, import_step
from OCP.BRepBuilderAPI import BRepBuilderAPI_Sewing

from quiver.bom import REPO_ROOT, load_bom
from quiver.design import FRAME_PLATES

# The other "laser-cut" items include hollow sections and bent stock.
PLATES = {**FRAME_PLATES, "3324": 5}
MOUNT_SHA256 = "6981091f7a4da20217a2593ffc58cd74add04605aa6dd4a2582b329fbf0d9b5d"
CAP_SHA256 = "c3f3be3459d05771f2e371c4fed2c987128d0acca2cfd3e5a67cbb556473123c"


def single_body(shape):
    solids = shape.solids()
    if len(solids) != 1 or not shape.is_valid or solids[0].volume <= 0:
        raise ValueError("expected one valid solid of positive volume")
    return solids[0]


def check_dxf(path, face):
    """Read the actual exchange file back and check its planar boundaries."""
    doc = ezdxf.readfile(path)
    entities = list(doc.modelspace())
    if doc.units != ezdxf.units.MM or not entities or doc.audit().has_errors:
        raise ValueError(f"{path}: invalid drawing or units")
    if any(e.dxftype() not in ("LINE", "ARC", "CIRCLE") for e in entities):
        raise ValueError(f"{path}: unsupported entity")
    circles = [e for e in entities if e.dxftype() == "CIRCLE"]
    edges = list(edgesmith.edges_from_entities_2d(entities))
    chains = edgeminer.find_all_simple_chains(edgeminer.Deposit(edges, gap_tol=1e-5)) if edges else []
    if (len(edges) + len(circles) != len(entities)
            or len(chains) + len(circles) != len(face.wires())
            or not all(edgeminer.is_loop(c, gap_tol=1e-5) for c in chains)):
        raise ValueError(f"{path}: open or missing profile")
    lengths = [2 * pi * c.dxf.radius for c in circles] + [sum(e.length for e in c) for c in chains]
    box = bbox.extents(entities)
    ref = face.bounding_box()
    if (not np.allclose(sorted(lengths), sorted(w.length for w in face.wires()), rtol=0, atol=1e-4)
            or not np.allclose([box.extmin, box.extmax], [tuple(ref.min), tuple(ref.max)],
                               rtol=0, atol=1e-4)):
        raise ValueError(f"{path}: DXF bounds or perimeter changed")
    return len(lengths)


def plate(body, thickness, path):
    top = body.faces().sort_by(Axis.Z)[-1]
    box = body.bounding_box()
    if (top.geom_type != GeomType.PLANE or top.normal_at().Z < 0.999999
            or not isclose(box.size.Z, thickness, abs_tol=1e-5)
            or not isclose(body.volume, top.area * thickness, rel_tol=1e-7)):
        raise ValueError(f"{path}: check plate thickness and cross-section")
    face = top.translate((0, 0, -box.max.Z))
    drawing = ExportDXF()
    drawing.add_shape(face)
    drawing.write(str(path))
    return check_dxf(path, face)


def sew_faces(faces, tolerance):
    sew = BRepBuilderAPI_Sewing(tolerance)
    for face in faces:
        sew.Add(face.wrapped)
    sew.Perform()
    if sew.NbFreeEdges() or sew.NbMultipleEdges() or sew.NbDeletedFaces():
        raise ValueError("sewing did not form a closed shell")
    return single_body(Solid(Shell(sew.SewedShape())))


def split_cone(body):
    """OCC drops this conical face when tessellating across its seam."""
    faces = body.faces()
    cone, = [f for f in faces if f.geom_type == GeomType.CONE and 360 < f.area < 361]
    halves = cone.split(Plane.YZ.offset(43.75), keep=Keep.BOTH)
    pieces = [part for half in halves for part in (half if isinstance(half, list) else [half])]
    result = sew_faces([f for f in faces if f != cone] + pieces, 0.0001)
    if (not isclose(result.volume, body.volume, rel_tol=1e-6)
            or not isclose(result.area, body.area, rel_tol=1e-6)):
        raise ValueError("check 2321 after face split")
    return result


def cap_candidate(shape, digest, path):
    """Sew across one self-intersecting sliver on this specific STEP revision."""
    if digest != CAP_SHA256:
        raise ValueError("changed 2412 source requires fresh review")
    faces = shape.faces()
    bad = [f for f in faces if not f.is_valid]
    if len(bad) != 1 or bad[0].geom_type != GeomType.PLANE or bad[0].area > 1:
        raise ValueError("unexpected cap defect")
    result = sew_faces([face for face in faces if face != bad[0]], 0.01)
    if not export_step(result, path):
        raise ValueError("cap STEP export failed")
    reread = single_body(import_step(path))
    for candidate in (result, reread):
        box, original = candidate.bounding_box(), shape.bounding_box()
        if (len(candidate.faces()) != len(faces) - 1
                or not isclose(candidate.volume, shape.volume, rel_tol=0.00005)
                or (box.min - original.min).length > 0.01 or (box.max - original.max).length > 0.01):
            raise ValueError("cap repair changed geometry beyond review limits")
    return reread


def printable_body(item_id, shape, digest, directory):
    if item_id == "2311" and len(shape.solids()) != 1:
        # The adapter is the only SOLID child. All other children are hardware.
        bodies = [child for child in shape.children if child.label == "SOLID"]
        if len(bodies) != 1 or len(shape.solids()) != 34:
            raise ValueError("check 2311 assembly before extracting the adapter")
        return single_body(bodies[0])
    if item_id == "2321" and digest == MOUNT_SHA256:
        return split_cone(single_body(shape))
    if item_id == "2412" and not shape.is_valid:
        return cap_candidate(shape, digest, directory / "2412_review_candidate.step")
    return single_body(shape)


def read_stl(path):
    raw = path.read_bytes()
    count = int.from_bytes(raw[80:84], "little")
    if not count or len(raw) != 84 + 50 * count:
        raise ValueError(f"{path}: invalid binary STL")
    dtype = np.dtype([("normal", "<3f"), ("vertices", "<f4", (3, 3)), ("attr", "<u2")])
    return np.frombuffer(raw, dtype=dtype, offset=84)


def remove_collapsed(path):
    """Omit only triangles having identical vertices after float32 conversion."""
    records = read_stl(path)
    xyz = records["vertices"]
    repeated = np.any(np.all(xyz == np.roll(xyz, 1, axis=1), axis=2), axis=1)
    if repeated.any():
        kept = records[~repeated]
        path.write_bytes(path.read_bytes()[:80] + len(kept).to_bytes(4, "little") + kept.tobytes())


def check_stl(path, volume):
    """Require paired, opposite edges and compare signed mesh volume in mm³."""
    triangles = read_stl(path)["vertices"].astype(float)
    if not np.isfinite(triangles).all():
        raise ValueError(f"{path}: non-finite vertex")
    a, b, c = triangles.transpose(1, 0, 2)
    normals = np.cross(b - a, c - a)
    if np.any(np.linalg.norm(normals, axis=1) == 0):
        raise ValueError(f"{path}: degenerate triangle")
    _, indices = np.unique(triangles.reshape(-1, 3), axis=0, return_inverse=True)
    ids = indices.reshape(-1, 3)
    scale = ids.max() + 1
    other = np.roll(ids, 1, axis=1)
    edges = np.sort((ids * scale + other).ravel())
    if np.any(np.diff(edges) == 0) or not np.array_equal(edges, np.sort((other * scale + ids).ravel())):
        raise ValueError(f"{path}: open, duplicated or reversed mesh edge")
    if not isclose((a * normals).sum() / 6, volume, rel_tol=0.005):
        raise ValueError(f"{path}: mesh and solid volumes differ")
    return len(triangles)


def resize_plate(source, thickness, target, *, anchor_bottom):
    """Re-extrude a uniform plate from its unchanged mating plane."""
    body = single_body(import_step(source))
    ordered = body.faces().sort_by(Axis.Z)
    bottom, top = ordered[0], ordered[-1]
    for face in (bottom, top):
        if (face.geom_type != GeomType.PLANE or abs(face.normal_at().Z) < 0.999999
                or not isclose(face.area * body.bounding_box().size.Z, body.volume, rel_tol=1e-7)):
            raise ValueError(f"{source}: expected a constant-section plate")
    anchor = bottom if anchor_bottom else top
    solid = single_body(Solid.extrude(anchor, (0, 0, thickness if anchor_bottom else -thickness)))
    if not export_step(solid, target):
        raise ValueError(f"plate STEP export failed: {target}")
    check = single_body(import_step(target))
    if (not isclose(check.volume, thickness * anchor.area, rel_tol=1e-7)
            or len(check.faces().sort_by(Axis.Z)[-1].wires()) != len(anchor.wires())):
        raise ValueError(f"{target}: plate volume or boundary count changed on reimport")


def generate(directory, bom=None, *, resized=None):
    rows = []
    for item in (bom or load_bom()).items():
        if item.id not in PLATES and item.sourcing != "3d-print":
            continue
        path = REPO_ROOT / item.design_ref
        thickness = PLATES.get(item.id)
        if resized and item.id in resized:
            path, thickness = resized[item.id]
        digest = sha256(path.read_bytes()).hexdigest()
        shape = import_brep(path) if path.suffix == ".brep" else import_step(path)
        if item.id in PLATES:
            solid = single_body(shape)
            out = directory / (path.stem + ".dxf")
            loops = plate(solid, thickness, out)
            triangles = ""
        else:
            solid = printable_body(item.id, shape, digest, directory)
            out = directory / (path.stem + ".stl")
            if not export_stl(solid, out, tolerance=0.01, angular_tolerance=0.1):
                raise ValueError(f"{path}: STL export failed")
            remove_collapsed(out)
            triangles = check_stl(out, solid.volume)
            loops = ""
        variant = {"2331": "holybro-f9p", "2333": "here4"}.get(item.id, "both")
        size = [round(x, 4) for x in solid.bounding_box().size]
        rows.append([item.id, variant, item.material, item.qty, out.name, *size, loops, triangles,
                     round(solid.volume, 4), digest])
        print(out.name, flush=True)
    with (directory / "parts.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["id", "gps", "material", "qty", "file", "x_mm", "y_mm", "z_mm",
                         "loops", "triangles", "volume_mm3", "source_sha256"])
        writer.writerows(rows)
    from quiver.review.drawings import generate as draw
    draw(directory)
    from quiver.review.inspection import generate as inspect
    inspect(directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=REPO_ROOT / "build/part-review")
    output = parser.parse_args().output
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as temp:
        generate(Path(temp))
        for path in Path(temp).iterdir():
            path.replace(output / path.name)
    print(f"Review only. See {output / 'parts.csv'}")


if __name__ == "__main__":
    main()
