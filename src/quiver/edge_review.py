"""Publish measured 3320 outline and contact results in an offline comparison."""

import argparse
import json
from math import isclose, isfinite
from pathlib import Path

from quiver.battery_edge import CUT
from quiver.battery_mesh import LEVELS
from quiver.bom import REPO_ROOT
from quiver.edge_margins import RULE, TRIALS, margin, routes
from quiver.network_review import read

DATA = REPO_ROOT / "verification/battery-edge"


def measurements(folder=DATA):
    traces = list(routes())
    copper = []
    for shape, radius, net, kind in traces:
        points = [[round(v.X, 6), round(v.Y, 6)] for v in shape.vertices()]
        copper.append({"points": points, "radius": radius, "net": net, "kind": kind})
    layouts = read(folder / "checks.csv")
    margins = read(folder / "sweep.csv")
    if len(margins) != 2 * len(TRIALS):
        raise ValueError("incomplete measurements")
    for idx, (row, cut) in enumerate(zip(layouts, TRIALS, strict=True)):
        if (float(row["width_mm"]), float(row["depth_mm"])) != cut:
            raise ValueError("wrong outline")
        row["candidate"] = cut == CUT
        for sign, side in [(-1, "left"), (1, "right")]:
            m = margins[idx * 2 + int(sign == 1)]
            expected, net, kind, _, _ = margin(traces, sign, *cut)
            if (
                (float(m["width_mm"]), float(m["depth_mm"])) != cut
                or m["side"] != side
                or m["net"] != net
                or m["kind"] != kind
                or not isfinite(float(m["face_to_pack_mm"]))
                or float(m["face_to_pack_mm"]) < 0
                or not isclose(expected - RULE, float(m["above_rule_mm"]), abs_tol=1e-6)
                or not isclose(expected, float(m["trace_or_via_mm"]), abs_tol=1e-6)
            ):
                raise ValueError("routed copper check changed")
            row[side] = m
    mesh = read(folder / "mesh.csv")
    raw = read(folder / "regions.csv")
    if len(mesh) != 10 * len(LEVELS) or len(raw) != 17:
        raise ValueError("expected complete contact records")
    levels = []
    for d in LEVELS:
        subset = [r for r in mesh if float(r["deflection_mm"]) == d]
        if {(int(r["board_solid"]), int(r["pack_solid"])) for r in subset} != {
            (a, b) for a in (82, 146, 147, 148, 166) for b in (17, 18)
        }:
            raise ValueError("incomplete mesh comparison")
        pins = {}
        for r in subset:
            volumes = [float(v) for v in r["volumes_mm3"].split("|") if v]
            if (
                len(volumes) != int(r["pieces"])
                or any(not isfinite(v) or v <= 0 for v in volumes)
                or not isclose(sum(volumes), float(r["overlap_mm3"]), abs_tol=1e-6)
            ):
                raise ValueError("inconsistent mesh volumes")
            if int(r["pieces"]) and r["board_solid"] in ("146", "166"):
                for label, vol in zip(
                    r["labels"].split("|"), r["volumes_mm3"].split("|"), strict=True
                ):
                    if label in pins:
                        raise ValueError("duplicate contact column")
                    pins[label] = float(vol)
        if set(pins) != {f"J{j} P{i}" for j in (9, 10) for i in range(1, 7)}:
            raise ValueError("missing connector columns")
        levels.append(
            {
                "deflection": d,
                "pins": pins,
                "pieces": sum(int(r["pieces"]) for r in subset),
                "total": sum(float(r["overlap_mm3"]) for r in subset),
            }
        )
    return {
        "layouts": layouts,
        "copper": copper,
        "levels": levels,
        "raw": sum(float(r["volume_mm3"]) for r in raw),
    }


def render(target):
    raw = json.dumps(measurements(), allow_nan=False).replace("<", "\\u003c")
    html = (REPO_ROOT / "profiles/edge-review.html.in").read_text()
    with target.open("x") as f:
        f.write(html.replace("__EDGE__", raw))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, required=True)
    opt = cli.parse_args()
    render(opt.output)
