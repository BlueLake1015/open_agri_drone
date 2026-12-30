"""Measure pack clearance, routed copper and projected guide area at the 3320 corners."""

import argparse
import json
import re
from pathlib import Path

from build123d import Compound, Edge, Face, GeomType, Vertex
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common

from quiver.battery_edge import CUT, SOURCE, chamfer
from quiver.board_fit import common_volume, read_solids, write_csv
from quiver.bom import REPO_ROOT
from quiver.common import read_binary
from quiver.equipment.pcb.assembly import _BC_PCB_DZ
from quiver.stock_assembly import reference

TRIALS = [
    (4.04, 4.04),
    (4.28, 4.28),
    (4.24, 4.02),
    CUT,
    (4.27, 4.04),
    (4.28, 4.05),
    (4.30, 4.06),
    (4.32, 4.06),
    (4.36, 4.10),
    (4.4, 4.14),
]
RULE = 0.495


def routes(text=None):
    if text is None:
        text = SOURCE.read_text()
    chamfer(SOURCE.read_bytes(), *CUT)
    if (
        json.loads(SOURCE.with_suffix(".kicad_pro").read_text())["board"][
            "design_settings"
        ]["rules"]["min_copper_edge_clearance"]
        != RULE
    ):
        raise ValueError("review updated edge rules")
    nets = dict(re.findall(r'^\t\(net (\d+) "([^"]+)"\)', text, re.MULTILINE))
    for block in re.findall(
        r"^\t\((?:segment|via)\n.*?^\t\)$", text, re.MULTILINE | re.DOTALL
    ):
        ends = re.findall(r"\((?:at|start|end) ([-\d.]+) ([-\d.]+)\)", block)
        size = float(re.search(r"\((?:width|size) ([\d.]+)\)", block)[1])
        net = re.search(r"\(net (\d+)\)", block)[1]
        points = [(float(x) - 150, float(y) - 110, 0) for x, y in ends]
        # All candidate cuts lie inside |X|=36..42 and Y=36..41. Reject
        # only segments whose boxes are separated from both search zones.
        if size > 4 or len(points) not in (1, 2):
            raise ValueError("unexpected routed feature")
        if max(p[1] for p in points) < 32 or max(abs(p[0]) for p in points) < 33:
            continue
        shape = Vertex(*points[0]) if len(points) == 1 else Edge.make_line(*points)
        yield shape, size / 2, nets.get(net, net), "via" if len(ends) == 1 else "track"


def margin(traces, sign, width, depth):
    chord = Edge.make_line(
        ((41.75 - width) * sign, 40.75, 0), (41.75 * sign, 40.75 - depth, 0)
    )
    gaps = []
    for shape, radius, name, kind in traces:
        distance, point, _ = shape.distance_to_with_closest_points(chord)
        gaps.append(
            (distance - radius, name, kind, round(point.X, 6), round(point.Y, 6))
        )
    return min(gaps)


def project(board, guide):
    def horizontal(s, z):
        return max(
            (
                f
                for f in s.faces()
                if f.geom_type == GeomType.PLANE
                and abs(f.normal_at().Z) > 0.999999
                and abs(f.center().Z - z) < 1e-5
            ),
            key=lambda f: f.area,
        )

    top = horizontal(board, -10.29)
    foot = horizontal(guide, -10.2)
    op = BRepAlgoAPI_Common(top.wrapped, foot.translate((0, 0, -0.09)).wrapped)
    if not op.IsDone() or op.Shape().IsNull():
        raise ValueError("face projection failed")
    common = Compound(op.Shape())
    if not common.is_valid or not common.faces():
        raise ValueError("guide footprint missing")
    return sum(f.area for f in common.faces())


def sweep(plug):
    copper = list(routes())
    for width, depth in TRIALS:
        for sign in (-1, 1):
            p = ((41.75 - width) * sign, -151.75, -11.8)
            q = (41.75 * sign, -151.75 + depth, -11.8)
            face = Face.extrude(Edge.make_line(p, q), (0, 0, 1.51))
            gap = face.distance_to(plug)
            edge, net, kind, x, y = margin(copper, sign, width, depth)
            yield {
                "side": "left" if sign < 0 else "right",
                "width_mm": width,
                "depth_mm": depth,
                "face_to_pack_mm": round(gap, 7),
                "trace_or_via_mm": round(edge, 7),
                "above_rule_mm": round(edge - RULE, 7),
                "net": net,
                "kind": kind,
                "plot_x_mm": x,
                "plot_y_down_mm": y,
            }


def run(folder, board, assembly, out):
    _, items, steps = reference(folder, ["2312", "2313"], 1)
    plug = read_binary(steps[REPO_ROOT / items["3410"]["design_ref"]]).solids()[18]
    parts = (
        read_binary(assembly / "models/3320.binbrep")
        .translate((0, 0, _BC_PCB_DZ))
        .solids()
    )
    (original,) = read_solids(board / "original.step")
    original = original.translate((-150, -1, -11.8))
    revised = parts[82]
    width, depth = json.loads((board / "board.json").read_text())["cut_mm"]
    if (width, depth) != CUT:
        raise ValueError("run the nominal cut first")
    results = list(sweep(plug))
    rows = []
    for i, side in [(148, "left"), (147, "right")]:
        old = project(original, parts[i])
        new = project(revised, parts[i])
        rows.append(
            {
                "guide": i,
                "side": side,
                "projected_before_mm2": round(old, 7),
                "projected_after_mm2": round(new, 7),
                "loss_percent": round(100 * (1 - new / old), 5),
            }
        )
    distance, p, q = revised.distance_to_with_closest_points(plug)
    closest = min(
        r["face_to_pack_mm"] for r in results if (r["width_mm"], r["depth_mm"]) == CUT
    )
    if abs(distance - closest) > 1e-5 or common_volume(revised, plug) > 1e-6:
        raise ValueError("independent face and substrate checks disagree")
    out.mkdir(parents=True)
    write_csv(out / "sweep.csv", results)
    write_csv(out / "guides.csv", rows)
    (out / "gap.json").write_text(
        json.dumps(
            {"distance_mm": distance, "board_mm": list(p), "plug_mm": list(q)}, indent=2
        )
        + "\n"
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("reference", type=Path)
    cli.add_argument("board", type=Path)
    cli.add_argument("assembly", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    o = cli.parse_args()
    run(o.reference, o.board, o.assembly, o.output)
