"""Generate an independent 2311 trial from a deck sketch, bosses, rib and hole table."""

import argparse
import json
from hashlib import sha256
from math import asin, cos, pi, sin, sqrt
from pathlib import Path

from build123d import Axis, Edge, Face, SkipClean, Solid, Wire, export_brep

from quiver.feature_stock import editor, rebuild
from quiver.frame import number, sketch_face
from quiver.part_review import single_body


def boss(x, y, level, radius, height, root):
    """Meridian arc tangent to the deck and trimmed by the requested boss height."""
    h = min(root, height)
    theta = asin((root - h) / root)
    major = radius + sqrt(root**2 - (root - h) ** 2)

    def profile(q):
        return (x + major - root * cos(q), y, level + root - root * sin(q))

    top = x, y, level + height
    base = x, y, level
    curves = [
        Edge.make_line(base, profile(pi / 2)),
        Edge.make_three_point_arc(
            profile(pi / 2), profile((pi / 2 + theta) / 2), profile(theta)
        ),
    ]
    p = profile(theta)
    if height > h:
        p = x + radius, y, level + height
        curves.append(Edge.make_line(profile(theta), p))
    curves.extend([Edge.make_line(p, top), Edge.make_line(top, base)])
    axis = Axis(base, (0, 0, 1))
    # Place the revolution seam away from the edge of the deck cutout.
    return Solid.revolve(Face(Wire(curves)), 360, axis).rotate(axis, 40)


def rib(spec, level):
    x, y1, y2, r, h = [
        number(spec[k]) for k in ("x", "start_y", "end_y", "radius", "height")
    ]
    if min(y2 - y1, r, h) <= 0:
        raise ValueError("invalid rib")
    outline = Wire(
        [
            Edge.make_line((x - r, y2, level), (x - r, y1, level)),
            Edge.make_three_point_arc(
                (x - r, y1, level), (x, y1 - r, level), (x + r, y1, level)
            ),
            Edge.make_line((x + r, y1, level), (x + r, y2, level)),
            Edge.make_three_point_arc(
                (x + r, y2, level), (x, y2 + r, level), (x - r, y2, level)
            ),
        ]
    )
    return Solid.extrude(Face(outline), (0, 0, h))


def construct(spec):
    t, root = number(spec["thickness"]), number(spec["root_radius"])
    if min(t, root) <= 0 or not spec["posts"]:
        raise ValueError("positive deck, fillet and at least one boss required")
    base = spec["deck"]["level"]
    level = base + t
    section = sketch_face("-Z", spec["deck"])
    deck = Solid.extrude(section, (0, 0, t))
    additions = []
    slots = {}
    for post in spec["posts"]:
        x, y, r, h, d = [
            number(post[k]) for k in ("x", "y", "radius", "height", "bore")
        ]
        key = post["id"]
        if min(h, d) <= 0 or d >= 2 * r or key in slots:
            raise ValueError("invalid boss or duplicate ID")
        slots[key] = {"axis": "Z", "start": [x, y, base], "depth": t + h, "diameter": d}
        additions.append(boss(x, y, level, r, h, root))
    additions.append(rib(spec["rib"], level))
    limit = Solid.extrude(
        section,
        (
            0,
            0,
            t + 1 + max([p["height"] for p in spec["posts"]] + [spec["rib"]["height"]]),
        ),
    )
    full = single_body(deck.fuse(*additions).clean())
    with SkipClean():
        stock = single_body(full.intersect(limit))
    return stock, slots


def recipe_editor(recipe, target):
    """Sample ordered edges for a plan view, retaining analytic coordinates in the JSON."""
    from quiver.bom import REPO_ROOT

    data = json.loads(recipe.read_text())
    face = sketch_face("-Z", data["deck"])
    paths = []
    for wire in [face.outer_wire(), *face.inner_wires()]:
        points = []
        for edge in wire.order_edges():
            start, end = edge @ 0, edge @ 1
            if points and (points[-1] - start).length > 1e-4:
                raise ValueError("unexpected edge order")
            if not points:
                points = [start]
            if edge.geom_type.name != "LINE":
                points.extend(edge @ (i / 20) for i in range(1, 20))
            points.append(end)
        paths.append("M" + "L".join(f"{p.X:.5f} {-p.Y:.5f}" for p in points) + "Z")
    html = (REPO_ROOT / "profiles/adapter.html.in").read_text()
    raw = json.dumps(data, allow_nan=False).replace("<", "\\u003c")
    with target.open("x") as f:
        f.write(html.replace("__DECK__", "".join(paths)).replace("__RECIPE__", raw))


def generate(recipe, out):
    spec = json.loads(recipe.read_text())
    body, slots = construct(spec)
    stock = out / "stock"
    stock.mkdir(parents=True)
    file = stock / "2311.brep"
    if not export_brep(body, file):
        raise ValueError("failed native adapter export")
    inputs = {
        k: spec[k] for k in ("source_sha256", "source_volume_mm3", "source_area_mm2")
    }
    inputs.update(
        part="2311",
        stock_sha256=sha256(file.read_bytes()).hexdigest(),
        bores=slots,
        recipe_sha256=sha256(recipe.read_bytes()).hexdigest(),
    )
    (stock / "2311.json").write_text(
        json.dumps(inputs, indent=2, allow_nan=False) + "\n"
    )
    report = rebuild("2311", stock, out, step=True)
    report["recipe_sha256"] = inputs["recipe_sha256"]
    report["status"] = "HOLD"
    (out / "recipe.json").write_bytes(recipe.read_bytes())
    (out / "review.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n"
    )
    editor(stock, out / "editor.html", ["2311"])
    recipe_editor(recipe, out / "adapter.html")
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("recipe", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    opt = cli.parse_args()
    if opt.output.exists():
        cli.error("choose a new output directory")
    print(generate(opt.recipe, opt.output))
