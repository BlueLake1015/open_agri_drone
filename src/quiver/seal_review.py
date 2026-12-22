"""Measure the 2411 seal groove centerline from both lips, without assigning a cut length."""
import argparse
from hashlib import sha256
import json
from math import isclose, pi
from pathlib import Path
from build123d import GeomType, import_step

from quiver.bom import REPO_ROOT, load_bom
from quiver.clearance import source_digest


def profile(wire, radius):
    edges = wire.edges()
    arcs = [e for e in edges if e.geom_type == GeomType.CIRCLE]
    lines = [e.length for e in edges if e.geom_type == GeomType.LINE]
    if (len(edges) == 16 and len(arcs) == len(lines) == 8 and wire.is_closed
            and all(isclose(e.radius, radius, abs_tol=1e-5) for e in arcs)
            and isclose(sum(e.length for e in arcs), 2*pi*radius, abs_tol=1e-5)):
        return dict(radius_mm=radius, length_mm=round(wire.length, 6),
                    lines_mm=sorted(round(x, 6) for x in lines),
                    centers=sorted([round(x, 5) for x in e.arc_center] for e in arcs))


def study():
    path = REPO_ROOT/load_bom().by_id()["2411"].design_ref
    digest = sha256(path.read_bytes()).hexdigest()
    if digest != source_digest("2411"):
        raise ValueError("enclosure revision changed")
    body = import_step(path)
    wires = [w for f in body.faces() if f.geom_type == GeomType.PLANE and f.normal_at().Z > 0.99999
             and abs(f.center().Z - 52) < 1e-5 for w in f.wires()]
    sides = []
    for radius in (26, 34):
        lip, = [data for w in wires if (data := profile(w, radius))]
        sides.append(lip)
    a, b = sides
    if a["centers"] != b["centers"] or a["lines_mm"] != b["lines_mm"]:
        raise ValueError("groove edges differ")
    length = (a["length_mm"]+b["length_mm"])/2
    if abs(length-sum(a["lines_mm"])-2*pi*30) > 1e-5:
        raise ValueError("centerline arithmetic differs")
    return dict(part="2411", sha256=digest, bom="FAST-036", step=20, nominal_path_mm=round(length, 5),
                width_mm=b["radius_mm"]-a["radius_mm"], lips=sides,
                status="HOLD. No allowances for splice, compression, stretch or waste.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    result = study()
    with args.output.open("x") as stream:
        stream.write(json.dumps(result, indent=2)+"\n")
