"""Generate an offline, rotatable review of placed CAD. Meshes are display approximations."""
import base64
import csv
import gzip
import json
from pathlib import Path

import numpy as np
import yaml

from quiver.bom import REPO_ROOT


def revolved_strip(face, vertices, triangles):
    """Display a rectangular cone or cylinder patch only if its full UV area agrees."""
    from build123d import GeomType
    from OCP.BRepAdaptor import BRepAdaptor_Surface

    if face.geom_type not in (GeomType.CONE, GeomType.CYLINDER) or face.inner_wires():
        return False
    surface = BRepAdaptor_Surface(face.wrapped)
    u = np.linspace(surface.FirstUParameter(), surface.LastUParameter(), 97)
    v = [surface.FirstVParameter(), surface.LastVParameter()]
    points = np.array([surface.Value(x, y).Coord() for x in u for y in v])
    cells = np.array([[i, i+1, i+2] if i % 2 == 0 else [i, i+2, i+1]
                      for i in range(len(points)-2)])
    a, b, c = points[cells].transpose(1, 0, 2)
    area = np.linalg.norm(np.cross(b-a, c-a), axis=1).sum() / 2
    if area < 1e-6 or not np.isclose(area, face.area, rtol=0.001):
        return False
    triangles.extend((cells + len(vertices)).tolist())
    vertices.extend(points.tolist())
    return True


def trimmed_patch(face, vertices, triangles):
    """Approximate a tiny trimmed spline for display when native meshing failed."""
    from build123d import GeomType
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.TopAbs import TopAbs_IN, TopAbs_ON
    from OCP.gp import gp_Pnt2d

    if face.geom_type != GeomType.BSPLINE or not 0 < face.area <= 1 or face.inner_wires():
        return False
    surface = BRepAdaptor_Surface(face.wrapped)
    n = 48
    u = np.linspace(surface.FirstUParameter(), surface.LastUParameter(), n+1)
    v = np.linspace(surface.FirstVParameter(), surface.LastVParameter(), n+1)
    points = np.array([surface.Value(x, y).Coord() for x in u for y in v])
    cells = []
    for i, x in enumerate((u[1:]+u[:-1])/2):
        for j, y in enumerate((v[1:]+v[:-1])/2):
            if BRepClass_FaceClassifier(face.wrapped, gp_Pnt2d(x,y), 1e-8).State() in (TopAbs_IN, TopAbs_ON):
                a = i*(n+1)+j
                cells.extend([[a,a+n+1,a+1],[a+1,a+n+1,a+n+2]])
    if not cells:
        return False
    used, remap = np.unique(cells, return_inverse=True)
    a, b, c = points[cells].transpose(1,0,2)
    area = np.linalg.norm(np.cross(b-a,c-a),axis=1).sum()/2
    if not np.isclose(area, face.area, rtol=0.01):
        return False
    triangles.extend((remap.reshape(-1,3)+len(vertices)).tolist())
    vertices.extend(points[used].tolist())
    return True


def mesh(part):
    """Emit indexed triangles with signed 0.05 mm display coordinates, in assembly axes."""
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    from build123d import Face
    from OCP.BRep import BRep_Tool
    from OCP.TopAbs import TopAbs_Orientation
    from OCP.TopLoc import TopLoc_Location

    fine = len(part.solids()) > 20
    mesher = BRepMesh_IncrementalMesh(part.wrapped, 0.025 if fine else 0.16, False, 0.45, True)
    if not mesher.IsDone():
        raise ValueError("display tessellation failed")
    vertices, triangles, missing, patches = [], [], [], []
    for face in part.faces():
        loc = TopLoc_Location()
        poly = BRep_Tool.Triangulation_s(face.wrapped, loc)
        if poly is None:
            if abs(face.area) < 1e-10 or revolved_strip(face, vertices, triangles):
                continue
            # Re-mesh an isolated copy so its shared edges do not disturb other faces.
            face = Face(BRepBuilderAPI_Copy(face.wrapped).Shape())
            BRepMesh_IncrementalMesh(face.wrapped, 0.005, False, 0.15, False)
            poly = BRep_Tool.Triangulation_s(face.wrapped, loc)
            if poly is None:
                if trimmed_patch(face, vertices, triangles):
                    patches.append(round(face.area, 5))
                else:
                    missing.append(round(face.area, 5))
                continue
        transform = loc.Transformation()
        offset = len(vertices) - 1
        for i in range(1, poly.NbNodes()+1):
            vertices.append(poly.Node(i).Transformed(transform).Coord())
        reverse = face.wrapped.Orientation() == TopAbs_Orientation.TopAbs_REVERSED
        for i in range(1, poly.NbTriangles()+1):
            a, b, c = poly.Triangle(i).Get()
            triangles.append((a+offset, c+offset, b+offset) if reverse else (a+offset, b+offset, c+offset))
    points = np.rint(np.asarray(vertices) * 20)
    if not triangles or not np.isfinite(points).all() or abs(points).max() > 32767:
        raise ValueError("missing faces or coordinates outside viewer range")
    xyz, indices = np.unique(points.astype("<i2"), axis=0, return_inverse=True)
    faces = indices.ravel()[np.asarray(triangles)].astype("<u4")
    keep = (faces[:, 0] != faces[:, 1]) & (faces[:, 0] != faces[:, 2]) & (faces[:, 1] != faces[:, 2])
    if not keep.any():
        raise ValueError("no visible triangles")
    payload = xyz.tobytes() + faces[keep].tobytes()
    return dict(omitted_mm2=missing, patches_mm2=patches, vertices=len(xyz), triangles=int(keep.sum()), lo=xyz.min(axis=0).tolist(),
                hi=xyz.max(axis=0).tolist(), data=base64.b64encode(gzip.compress(
                    payload, compresslevel=5, mtime=0)).decode("ascii"))


def render(directory, meshes, profile):
    def rows(name):
        with (directory / name).open(newline="", encoding="utf-8") as stream:
            return list(csv.DictReader(stream))

    parts = {r["id"]: r["name"] for r in rows("bom.csv")}
    data = {r["instance"]: r for r in rows("mass/instances.csv")}
    if not data or data.keys() != meshes.keys():
        raise ValueError("mesh inventory differs from mass records")
    for key, row in data.items():
        row.update(meshes[key], title=parts[key[:4]])
    pairs = []
    scanned = False
    if (directory / "interference").is_dir():
        summary = json.loads((directory / "interference/summary.json").read_text())
        all_rows = rows("interference/pairs.csv")
        pairs = [r for r in all_rows if r["overlap"] == "True"]
        if (len(all_rows) != summary["candidates"] or len(pairs) != summary["overlaps"]
                or summary["instances"] != len(data) or summary["incomplete"]):
            raise ValueError("incomplete interference report for viewer")
        scanned = True
        if any(r[k] not in meshes for r in pairs for k in ("left", "right")):
            raise ValueError("unknown contact pair")
    settings = yaml.safe_load(profile.read_text(encoding="utf-8"))
    payload = dict(name=profile.parent.name, profile=settings, parts=list(data.values()), pairs=pairs, scanned=scanned)
    budget = directory / "mass/budget.json"
    payload["groups"] = json.loads(budget.read_text())["groups"] if budget.is_file() else []
    printing = directory / "printing.json"
    payload["printing"] = json.loads(printing.read_text()) if printing.is_file() else None
    template = (REPO_ROOT / "profiles/templates/assembly.html.in").read_text(encoding="utf-8")
    safe = json.dumps(payload, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    (directory / "assembly.html").write_text(template.replace("__PT3_DATA__", safe), encoding="utf-8")
