"""Generate a standalone section editor from actual pack, connector and print sections."""

import argparse
import json
from math import isfinite
from pathlib import Path

from build123d import Edge, GeomType, Plane, Vector, import_brep
from OCP.BRep import BRep_Tool
from OCP.BRepTools import BRepTools_WireExplorer

from quiver.battery_bay import BOUNDS, DEFAULT, validate
from quiver.bay_study import PACK_COUNT, cases
from quiver.bom import REPO_ROOT
from quiver.common import read_binary
from quiver.equipment.pcb.assembly import battery_board
from quiver.network_review import read
from quiver.stock_assembly import reference

X = 9.25


def paths(bodies):
    plane = Plane((X, 0, 0), z_dir=(1, 0, 0))
    result = []
    for body in bodies:
        section = body.intersect(plane)
        if section is None:
            continue
        for face in section.faces():
            d = ""
            for wire in face.wires():
                pts = []
                walker = BRepTools_WireExplorer(wire.wrapped)
                count = 0
                while walker.More():
                    count += 1
                    e = Edge(walker.Current())
                    start = Vector(BRep_Tool.Pnt_s(walker.CurrentVertex()))
                    if (start - e @ 0).length > (start - e @ 1).length:
                        e = e.reversed()
                    walker.Next()
                    n = 1 if e.geom_type == GeomType.LINE else 20
                    if pts and (pts[-1] - e @ 0).length > 0.0001:
                        raise ValueError(f"discontinuous section {pts[-1]} to {e @ 0}")
                    if not pts:
                        pts = [e @ 0]
                    pts.extend(e @ (i / n) for i in range(1, n + 1))
                if count != len(wire.edges()) or (pts[0] - pts[-1]).length > 0.0001:
                    raise ValueError("open section")
                d += "M" + "L".join(f"{p.Y:.5f} {-p.Z:.5f}" for p in pts) + "Z"
            result.append(d)
    if not result:
        raise ValueError("missing overlay")
    return result


def section_data(folder):
    _, items, steps = reference(folder, ["2312", "2313"], 1)

    def model(key):
        return steps[REPO_ROOT / items[key]["design_ref"]]

    battery = read_binary(model("3410")).solids()
    board = battery_board().solids()
    return {
        "x": X,
        "pack": paths([battery[1], battery[17], battery[18]]),
        "pcb": paths([board[82], board[146]]),
        "original": paths(
            [import_brep(model(k)).solids()[0] for k in ("2312", "2313")]
        ),
    }


EVIDENCE = REPO_ROOT / "verification/battery-bay"


def measurements(rows):
    expected = list(cases(validate(json.loads(DEFAULT.read_text()))))
    size = 2 * PACK_COUNT
    if len(rows) != size * len(expected):
        raise ValueError("incomplete sweep")
    for idx, (name, recipe) in enumerate(expected):
        volume = 0
        checks = {
            (part, solid) for part in ("2312", "2313") for solid in range(PACK_COUNT)
        }
        for row in rows[idx * size : (idx + 1) * size]:
            key = (row["part"], int(row["battery_solid"]))
            v = float(row["overlap_mm3"])
            if (
                row["case"] != name
                or key not in checks
                or not isfinite(v)
                or row["candidate"] not in ("True", "False")
                or (row["candidate"] == "False" and v != 0)
                or v < 0
                or any(float(row[k]) != recipe[k] for k in BOUNDS)
            ):
                raise ValueError("inconsistent sweep")
            checks.remove(key)
            volume += v
        yield {"recipe": recipe, "volume": volume}


def editor(target):
    slices = json.loads((EVIDENCE / "sections.json").read_text())
    if slices["x"] != X or not all(slices[k] for k in ("original", "pcb", "pack")):
        raise ValueError("missing reference sections")
    data = {
        "limits": BOUNDS,
        "cases": list(measurements(read(EVIDENCE / "sweep.csv"))),
        "slices": slices,
    }
    html = (REPO_ROOT / "profiles/battery-bay.html.in").read_text()
    with target.open("x") as out:
        out.write(
            html.replace(
                "__BAY_DATA__",
                json.dumps(data, allow_nan=False).replace("<", "\\u003c"),
            )
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--sections-from",
        type=Path,
        help="extract reference sections as JSON instead of generating HTML",
    )
    cli.add_argument("--output", type=Path, required=True)
    opt = cli.parse_args()
    if opt.sections_from:
        sections = section_data(opt.sections_from)
        with opt.output.open("x") as f:
            json.dump(sections, f, indent=2)
            f.write("\n")
    else:
        editor(opt.output)
