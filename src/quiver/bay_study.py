"""Measure the trial against all battery solids in the reference pose."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from math import isfinite
from multiprocessing import get_context
from pathlib import Path

from build123d import import_brep

from quiver.battery_bay import BOUNDS, DEFAULT, inserts, revise, validate
from quiver.board_fit import common_volume, overlaps, write_csv
from quiver.bom import REPO_ROOT
from quiver.common import read_binary
from quiver.part_review import single_body
from quiver.stock_assembly import reference

PACK_COUNT = 21


def cases(data):
    yield "nominal", data
    for name, (low, high) in BOUNDS.items():
        for label, limit in (("low", low), ("high", high)):
            yield f"{name}-{label}", data | {name: limit}


def evaluate(task):
    name, data, models = task
    battery = read_binary(models["3410"]).solids()
    if len(battery) != PACK_COUNT:
        raise ValueError("unexpected battery configuration")
    rows = []
    for key, center in inserts(data).items():
        body = revise(single_body(import_brep(models[key])), key, data, center)
        box = body.bounding_box()
        for i, solid in enumerate(battery):
            candidate = overlaps(box, solid.bounding_box(optimal=False))
            if candidate and not solid.is_valid:
                raise ValueError("invalid battery solid")
            volume = common_volume(body, solid) if candidate else 0.0
            rows.append(
                dict(
                    case=name,
                    part=key,
                    battery_solid=i,
                    candidate=candidate,
                    overlap_mm3=round(volume, 8),
                    **data,
                )
            )
    return rows


def gap(task):
    key, idx, data, models = task
    body = revise(single_body(import_brep(models[key])), key, data, inserts(data)[key])
    other = read_binary(models["3410"]).solids()[idx]
    volume = common_volume(body, other)
    distance, p, q = body.distance_to_with_closest_points(other)
    if (
        not isfinite(distance)
        or abs((p - q).length - distance) > 1e-5
        or (volume > 0 and distance > 1e-5)
    ):
        raise ValueError("inconsistent distance")
    return dict(
        part=key,
        battery_solid=idx,
        overlap_mm3=round(volume, 8),
        distance_mm=round(distance, 7),
        **{
            prefix + axis + "_mm": round(v, 7)
            for prefix, point in [("part_", p), ("battery_", q)]
            for axis, v in zip("xyz", point)
        },
    )


def study(folder, recipe, out, jobs):
    data = validate(json.loads(recipe.read_text()))
    _, items, steps = reference(folder, ["2312", "2313"], jobs)
    models = {
        key: steps[REPO_ROOT / items[key]["design_ref"]]
        for key in ("2312", "2313", "3410")
    }
    out.mkdir(parents=True)
    (out / "recipe.json").write_text(json.dumps(data, indent=2) + "\n")
    with ProcessPoolExecutor(jobs, mp_context=get_context("spawn")) as workers:
        distances = [
            workers.submit(gap, (k, i, data, models))
            for k in ("2312", "2313")
            for i in (1, 17, 18)
        ]
        groups = workers.map(evaluate, [(name, d, models) for name, d in cases(data)])
        write_csv(out / "sweep.csv", [row for group in groups for row in group])
        write_csv(out / "gaps.csv", [future.result() for future in distances])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("reference", type=Path)
    cli.add_argument("--recipe", type=Path, default=DEFAULT)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--jobs", type=int, default=4)
    opt = cli.parse_args()
    study(opt.reference, opt.recipe, opt.output, opt.jobs)
