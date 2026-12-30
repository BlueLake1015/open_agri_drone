"""Reconcile the drill map and recheck both 3320 corner cuts on the installed F9P trial."""

import argparse
import json
from math import isclose, pi
from pathlib import Path

import numpy as np
from build123d import Compound, Edge, Face, GeomType, Solid, export_step
from scipy.spatial import cKDTree

from quiver.battery_edge import SOURCE
from quiver.battery_edge_fit import wedge
from quiver.board_fit import (
    common_volume,
    compare_body,
    overlaps,
    read_solids,
    select_body,
    substrate_face,
    write_csv,
)
from quiver.edge_margins import RULE, margin, project, routes
from quiver.equipment.pcb.assembly import battery_board
from quiver.exit_paths import installed
from quiver.network_review import read
from quiver.part_review import single_body


def placed(path):
    (body,) = read_solids(path)
    return body.translate((-150, -1, -11.8))


def openings(body, rows):
    actual = []
    for w in substrate_face(body).inner_wires():
        (e,) = w.edges()
        if e.geom_type != GeomType.CIRCLE or not e.is_closed:
            raise ValueError("unexpected substrate opening")
        x, y, _ = e.arc_center
        actual.append([2 * e.radius, x + 150, y + 1])
    expected = np.array(
        [[float(r[k]) for k in ("diameter_mm", "x_mm", "y_mm")] for r in rows]
    )
    distances, indices = cKDTree(actual).query(expected, p=np.inf)
    if (
        len(actual) != len(rows)
        or len(set(indices)) != len(actual)
        or max(distances) > 0.000501
    ):
        raise ValueError("STEP and drill map differ")
    return {"count": len(rows), "max_axis_error_mm": round(float(max(distances)), 8)}


def stacks(body):
    face = substrate_face(body)
    yield 1.51, body
    yield (
        1.60,
        Solid.extrude(face.translate((0, 0, -11.845 - face.center().Z)), (0, 0, 1.6)),
    )


def screen(parts, body):
    for thickness, model in stacks(body):
        limit = model.bounding_box()
        for name, obj in sorted(parts.items()):
            if name.startswith("3320"):
                continue
            checks = 0
            volume = 0.0
            for solid in obj.solids():
                if overlaps(limit, solid.bounding_box(optimal=False)):
                    checks += 1
                    volume += common_volume(model, solid)
            if checks:
                print(thickness, name, checks, volume, flush=True)
            yield {
                "thickness_mm": thickness,
                "instance": name,
                "candidates": checks,
                "overlap_mm3": round(volume, 8),
            }


def corners(spec, layout, plug, board, bodies):
    traces = list(routes(layout.read_text()))
    for sign, side, index in ((-1, "left", 148), (1, "right", 147)):
        w, h = spec[side + "_cut_mm"]
        gap, net, kind, x, y = margin(traces, sign, w, h)
        guide = board[index]
        for thickness, body in stacks(bodies):
            z = -11.8 - (thickness - 1.51) / 2
            edge = Edge.make_line(
                ((41.75 - w) * sign, -151.75, z), (41.75 * sign, -151.75 + h, z)
            )
            face = Face.extrude(edge, (0, 0, thickness))
            d, p, q = face.distance_to_with_closest_points(plug)
            yield {
                "side": side,
                "thickness_mm": thickness,
                "width_mm": w,
                "depth_mm": h,
                "face_to_pack_mm": round(d, 7),
                "routed_mm": round(gap, 7),
                "above_rule_mm": round(gap - RULE, 7),
                "net": net,
                "kind": kind,
                "plot_x_mm": x,
                "plot_y_down_mm": y,
                "guide_area_mm2": round(project(bodies, guide), 7),
                "board_xyz_mm": json.dumps([round(a, 7) for a in p]),
                "pack_xyz_mm": json.dumps([round(a, 7) for a in q]),
            }


def verify_geometry(directory, parts, out):
    out.mkdir(parents=True)
    spec = json.loads((directory / "recipe.json").read_text())
    (board,) = [s.solids() for k, s in parts.items() if k.startswith("3320")]
    (pack,) = [s.solids() for k, s in parts.items() if k.startswith("3410")]
    if len(board) != 173 or len(pack) != 21 or len(parts) != 81:
        raise ValueError("expected the combined assembly")
    cuts = [
        wedge(i, *spec[k + "_cut_mm"], -11.8) for i, k in ((-1, "left"), (1, "right"))
    ]
    # Start at the uncut vendor substrate so a custom cut can also shrink.
    cut = single_body(battery_board().solids()[82].cut(*cuts))
    records = {}
    for label in ("inset", "linked"):
        folder = directory / label
        rows = read(folder / "openings.csv")
        body = placed(folder / "substrate.step")
        drilled = placed(folder / "drilled.step")
        simple = [
            r for r in rows if r["kind"] != "PTH" or float(r["diameter_mm"]) > 0.6
        ]
        delta = body.volume - drilled.volume
        expected = sum(
            pi * 1.51 * (float(r["diameter_mm"]) / 2) ** 2
            for r in rows
            if r not in simple
        )
        match = compare_body(cut, body)
        if match["status"] != "match" or not isclose(delta, expected, abs_tol=1e-4):
            raise ValueError("Unexpected cut or drill geometry")
        records[label] = {
            "substrate": openings(body, simple),
            "drilled": openings(drilled, rows),
            "via_volume_mm3": round(delta, 7),
            "exchange": match,
        }
        print(label, records[label], flush=True)
    (out / "geometry.json").write_text(json.dumps(records, indent=2) + "\n")
    layout = directory / "inset/battery_pcb" / SOURCE.name
    write_csv(out / "corners.csv", list(corners(spec, layout, pack[18], board, body)))
    board[82] = drilled
    if not export_step(Compound(board), out / "3320-placed.step"):
        raise ValueError("board export failed")
    restored = read_solids(out / "3320-placed.step")
    if len(restored) != 173:
        raise ValueError("board exchange count")
    exported = select_body(restored, drilled)
    if (
        not exported.is_valid
        or not isclose(exported.volume, drilled.volume, abs_tol=1e-4)
        or openings(exported, rows) != records["linked"]["drilled"]
    ):
        raise ValueError("populated exchange changed the drilled substrate")
    rows = list(screen(parts, body))
    write_csv(out / "external.csv", rows)
    return int(any(r["overlap_mm3"] > 1e-6 for r in rows))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("run", "cad", "boards", "output"):
        cli.add_argument(name, type=Path)
    opt = cli.parse_args()
    raise SystemExit(
        verify_geometry(opt.boards, installed(opt.run, opt.cad), opt.output)
    )
