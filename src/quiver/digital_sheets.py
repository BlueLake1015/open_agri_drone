"""Make dimension sheets for the separate 2331 and battery trial models."""

import argparse
from pathlib import Path

import numpy as np
from build123d import export_stl, import_brep

from quiver.bores import groups
from quiver.desk_drawings import sheet
from quiver.part_review import check_stl, read_stl, single_body


def generate(bridge, bay, out):
    render_parts(
        out,
        (
            ("2331", bridge / "2331.brep", "F9P bridge trial"),
            ("2312", bay / "models/2312-trial.brep", "Battery mount trial 7"),
            ("2313", bay / "models/2313-trial.brep", "Thicker cover trial"),
        ),
    )


def render_parts(out, parts):
    out.mkdir(parents=True)
    for key, path, name in parts:
        body = single_body(import_brep(path))
        mesh = out / (key + ".stl")
        if not export_stl(body, mesh, tolerance=0.005, angular_tolerance=0.1):
            raise ValueError("mesh export failed")
        # Binary STL rounds to float32. Drop only triangles whose two vertices
        # became identical, then require opposite closed edges and volume agreement.
        triangles = read_stl(mesh)
        vertices = triangles["vertices"]
        keep = ~(vertices == np.roll(vertices, 1, axis=1)).all(axis=2).any(axis=1)
        if not keep.all():
            mesh.write_bytes(
                bytes(80)
                + int(keep.sum()).to_bytes(4, "little")
                + triangles[keep].tobytes()
            )
        dims = {k + "_mm": v for k, v in zip("xyz", body.bounding_box().size)}
        row = dict(
            id=key,
            volume_mm3=body.volume,
            material="Material unverified",
            qty=1,
            triangles=check_stl(mesh, body.volume),
            **dims,
        )
        (out / (key + ".svg")).write_text(
            sheet(mesh, row, name, sum(map(len, groups(body).values())))
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("bridge", type=Path)
    cli.add_argument("bay", type=Path)
    cli.add_argument("output", type=Path)
    opt = cli.parse_args()
    generate(opt.bridge, opt.bay, opt.output)
