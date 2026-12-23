"""Cross-check the local 3320/3410 contacts with a separate mesh Boolean engine."""

import argparse
import json
from importlib.metadata import version
from math import isclose, isfinite
from pathlib import Path

import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepTools import BRepTools
from OCP.TopAbs import TopAbs_REVERSED
from OCP.TopLoc import TopLoc_Location

from quiver.bay_contacts import centers
from quiver.board_fit import common_solids, write_csv
from quiver.bom import REPO_ROOT
from quiver.clearance import tool
from quiver.common import read_binary
from quiver.equipment.pcb.assembly import _BC_PCB_DZ
from quiver.stock_assembly import reference

CASE_BOX = [-44, -171, -16, 44, -152, 1]
LEVELS = (0.01, 0.003, 0.001, 0.0004)


def mesh(body, deflection):
    import manifold3d as m

    BRepTools.Clean_s(body.wrapped)
    mesher = BRepMesh_IncrementalMesh(body.wrapped, deflection, False, 0.15, False)
    if not mesher.IsDone():
        raise ValueError("meshing failed")
    pts = []
    tris = []
    for f in body.faces():
        loc = TopLoc_Location()
        poly = BRep_Tool.Triangulation_s(f.wrapped, loc)
        if poly is None or not poly.NbTriangles():
            raise ValueError("incomplete triangulation")
        transform = loc.Transformation()
        offset = len(pts) - 1
        pts.extend(
            poly.Node(j).Transformed(transform).Coord()
            for j in range(1, poly.NbNodes() + 1)
        )
        rev = f.wrapped.Orientation() == TopAbs_REVERSED
        for tri in poly.Triangles():
            a, b, c = tri.Get()
            tris.append(
                (a + offset, c + offset, b + offset)
                if rev
                else (a + offset, b + offset, c + offset)
            )
    raw = m.Mesh64(np.array(pts), np.array(tris, dtype="uint64"))
    result = m.Manifold(raw.merge(1e-6))
    if (
        result.status() != m.Error.NoError
        or result.is_empty()
        or not isclose(result.volume(), body.volume, rel_tol=0.003)
    ):
        raise ValueError("check mesh orientation, closure and volume")
    return result


def compare(parts, level):
    import manifold3d as m

    meshes = {i: mesh(s, level) for i, s in parts.items()}
    for key, obj in meshes.items():
        print(level, key, obj.num_tri(), flush=True)
    names = centers()
    for i in (82, 146, 147, 148, 166):
        for j in (17, 18):
            contact = meshes[i] ^ meshes[j]
            if contact.status() != m.Error.NoError:
                raise ValueError("mesh intersection failed")
            pieces = sorted(contact.decompose(), key=lambda s: s.bounding_box()[0])
            total = contact.volume()
            if not isfinite(total) or not isclose(
                sum(p.volume() for p in pieces), total, abs_tol=1e-6
            ):
                raise ValueError("inconsistent contact decomposition")
            labels = []
            for piece in pieces:
                if piece.volume() <= 0:
                    raise ValueError("unexpected shell orientation")
                if i in (146, 166):
                    x0, _, _, x1, _, _ = piece.bounding_box()
                    (key,) = [k for k, x in names.items() if x0 < x < x1]
                    names.pop(key)
                    labels.append(" ".join(key))
                else:
                    labels.append("substrate" if i == 82 else "guide")
            yield {
                "deflection_mm": level,
                "board_solid": i,
                "pack_solid": j,
                "board_triangles": meshes[i].num_tri(),
                "pack_triangles": meshes[j].num_tri(),
                "pieces": len(pieces),
                "overlap_mm3": round(total, 7),
                "labels": "|".join(labels),
                "volumes_mm3": "|".join(f"{p.volume():.7f}" for p in pieces),
            }
    if names:
        raise ValueError("one or more connector columns missing from mesh comparison")


def run(folder, assembly, out):
    if version("manifold3d") != "4.0.0":
        raise ValueError("use manifold3d 4.0.0 for the recorded comparison")
    _, items, steps = reference(folder, ["2312", "2313"], 1)
    pack = read_binary(steps[REPO_ROOT / items["3410"]["design_ref"]]).solids()
    board = (
        read_binary(assembly / "models/3320.binbrep")
        .translate((0, 0, _BC_PCB_DZ))
        .solids()
    )
    if len(board) != 173 or len(pack) != 21:
        raise ValueError("unexpected models")
    # Keep the contact volume away from unmeshable, remote surfaces on the pack shell.
    (case,) = common_solids(pack[17], tool(CASE_BOX))
    parts = {17: case, 18: pack[18], **{i: board[i] for i in (82, 146, 147, 148, 166)}}
    out.mkdir(parents=True)
    records = []
    for level in LEVELS:
        records.extend(compare(parts, level))
        write_csv(out / "mesh.csv", records)
    (out / "mesh.json").write_text(
        json.dumps(
            {
                "manifold3d": version("manifold3d"),
                "case_box_mm": CASE_BOX,
                "angle_rad": 0.15,
                "levels_mm": LEVELS,
                "status": "HOLD",
            },
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("reference", type=Path)
    cli.add_argument("assembly", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    run(args.reference, args.assembly, args.output)
