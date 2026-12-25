"""Screen illustrative wire exits against the combined CAD, including the board bodies."""

import argparse
import json
from dataclasses import replace
from itertools import combinations
from pathlib import Path

import numpy as np
from build123d import Compound, Edge, Plane, Solid, Wire, export_step, import_brep

from quiver.assembly import make_assembly
from quiver.battery_edge import META
from quiver.board_fit import write_csv
from quiver.bom import REPO_ROOT
from quiver.design import use_design
from quiver.interference import instances
from quiver.network_review import read
from quiver.stock_assembly import reference
from quiver.variant import BOARD_MODELS

ROOT = REPO_ROOT / "verification"
DEFAULT = REPO_ROOT / "profiles/connector-exits.json"


def installed(run, cad):
    changes = {
        "2311": "2311-installed.brep",
        "2312": "2312-trial.brep",
        "2313": "2313-trial.brep",
        "2321": "2321.brep",
        "2331": "2331.brep",
        "3320": "3320.binbrep",
    }
    variant, items, steps = reference(run, ["2311", "2312", "2313", "2321", "2331"], 1)
    for k, file in changes.items():
        source = (
            BOARD_MODELS / META["model"]
            if k == "3320"
            else REPO_ROOT / items[k]["design_ref"]
        )
        steps[source] = cad / "models" / file
    with use_design(replace(variant.design, steps=steps)):
        parts = instances(make_assembly(primary_gps=variant.gps), variant.bom)
    parts["3310_main_pcb-1"] = import_brep(cad / "models/3310-placed.brep")
    if len(parts) != 81 or sorted(parts) != sorted(
        x["instance"] for x in read(cad / "mass/instances.csv")
    ):
        raise ValueError("assembly differs from combined inventory")
    return parts


def controls(row, config):
    if set(config) != set(json.loads(DEFAULT.read_text())) or any(
        type(v) not in (int, float) or not np.isfinite(v) for v in config.values()
    ):
        raise ValueError("invalid wire profile")
    z, h, up, along, r = (
        config[k]
        for k in (
            "battery_z_mm",
            "main_z_mm",
            "vertical_handle_mm",
            "diagonal_handle_mm",
            "radius_mm",
        )
    )
    offset = config[
        "j43_offset_mm" if row["id"] == "HAR-0002" else "j46_offset_mm"
    ] / np.sqrt(2)
    if not (
        -5 <= config["battery_y_offset_mm"] <= 5
        and 0 < r <= 2
        and -2 <= z < 10
        and 28 < h < 38
        and 4 <= offset <= 20
        and 0 < up < h - z
        and 0 < along <= 20
    ):
        raise ValueError("wire profile outside trial range")
    sign = 1 if float(row["ax"]) > 0 else -1
    a = np.array(
        [float(row["ax"]), float(row["ay"]) + config["battery_y_offset_mm"], z]
    )
    b = np.array([float(row["bx"]) - sign * offset, float(row["by"]) - offset, h])
    return np.array([a, a + [0, 0, up], b + [-sign * along, -along, 0], b])


def geometry(profile):
    paths = {}
    for row in read(ROOT / "combined/endpoints.csv"):
        key = row["id"] + "-" + row["wire"]
        p = controls(row, profile)
        e = Edge.make_bezier(*[tuple(v) for v in p])
        wire = Solid.sweep(
            Wire.make_circle(profile["radius_mm"], Plane(tuple(p[0]))), e
        )
        wire.label = key
        if not wire.is_valid or not np.isclose(
            wire.volume, np.pi * profile["radius_mm"] ** 2 * e.length, rtol=1e-4
        ):
            raise ValueError("invalid swept wire")
        paths[key] = (p, e, wire)
    return paths


def arc_length(p):
    from scipy.integrate import quad
    from scipy.interpolate import BPoly

    derivative = BPoly(p[:, None, :], [0, 1]).derivative()
    length, error = quad(lambda t: np.linalg.norm(derivative(t)), 0, 1)
    if not np.isfinite(length) or error > 1e-6:
        raise ValueError("unresolved wire length")
    return round(length, 6)


def metrics(p):
    from scipy.interpolate import BPoly

    c = BPoly(p[:, None, :], [0, 1])
    t = np.linspace(0, 1, 1001)
    v, a = c(t, 1), c(t, 2)
    radius = np.linalg.norm(v, axis=1) ** 3 / np.linalg.norm(np.cross(v, a), axis=1)
    if not np.isfinite(radius).all():
        raise ValueError("degenerate curve")
    return round(float(min(radius)), 5)


def split_hulls(p, levels=4):
    # De Casteljau subdivision. Every point on a subarc lies in the
    # convex hull of its controls, so box rejection is conservative.
    if not levels:
        yield p.min(axis=0) - 3, p.max(axis=0) + 3
        return
    q = (p[1:] + p[:-1]) / 2
    r = (q[1:] + q[:-1]) / 2
    m = (r[0] + r[1]) / 2
    yield from split_hulls(np.array([p[0], q[0], r[0], m]), levels - 1)
    yield from split_hulls(np.array([m, r[1], q[2], p[3]]), levels - 1)


def screen(parts, profile, out):
    out.mkdir(parents=True)
    (out / "recipe.json").write_text(json.dumps(profile, indent=2) + "\n")
    paths = geometry(profile)
    if not export_step(
        Compound(children=[w for p, e, w in paths.values()], label="Exit probes HOLD"),
        out / "exits.step",
    ):
        raise ValueError("STEP export failed")
    rows = []
    for a, b in combinations(paths, 2):
        distance = paths[a][1].distance_to(paths[b][1])
        if not np.isfinite(distance):
            raise ValueError("invalid wire separation")
        rows.append(
            {
                "first": a,
                "second": b,
                "axis_mm": round(distance, 6),
                "margin_mm": round(distance - 2 * profile["radius_mm"], 6),
            }
        )
    write_csv(out / "separation.csv", rows)
    limits = {
        key: np.array(list(split_hulls(p))).transpose(1, 0, 2)
        for key, (p, e, w) in paths.items()
    }
    scans = []
    count = 0
    for name, part in sorted(parts.items()):
        for i, s in enumerate(part.solids()):
            count += 1
            box = s.bounding_box(optimal=False)
            for key, (p, e, w) in paths.items():
                low, high = limits[key]
                if not (
                    (np.array(tuple(box.min)) <= high).all(axis=1)
                    & (np.array(tuple(box.max)) >= low).all(axis=1)
                ).any():
                    continue
                if not s.is_valid:
                    raise ValueError(f"invalid candidate {name} {i}")
                distance = e.distance_to(s)
                if not np.isfinite(distance):
                    raise ValueError("invalid distance")
                scans.append(
                    {
                        "path": key,
                        "instance": name,
                        "solid": i,
                        "axis_mm": round(distance, 6),
                    }
                )
        print(name, len(scans), flush=True)
    write_csv(out / "obstacles.csv", scans)
    results = []
    for key, (p, e, w) in paths.items():
        d = min([3.0] + [v["axis_mm"] for v in scans if v["path"] == key])
        gap = min(v["margin_mm"] for v in rows if key in (v["first"], v["second"]))
        results.append(
            {
                "path": key,
                "controls_mm": json.dumps(p.tolist()),
                "length_mm": arc_length(p),
                "sampled_bend_mm": metrics(p),
                "solid_margin_floor_mm": round(d - profile["radius_mm"], 6),
                "wire_margin_mm": gap,
            }
        )
    write_csv(out / "paths.csv", results)
    (out / "summary.json").write_text(
        json.dumps(
            {
                "instances": len(parts),
                "solids": count,
                "candidates": len(scans),
                "scope": "Hypothetical free wire only",
                "status": "HOLD",
            },
            indent=2,
        )
        + "\n"
    )
    return int(
        any(min(r["solid_margin_floor_mm"], r["wire_margin_mm"]) <= 0 for r in results)
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("reference", type=Path)
    cli.add_argument("cad", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--recipe", type=Path, default=DEFAULT)
    args = cli.parse_args()
    raise SystemExit(
        screen(
            installed(args.reference, args.cad),
            json.loads(args.recipe.read_text()),
            args.out,
        )
    )
