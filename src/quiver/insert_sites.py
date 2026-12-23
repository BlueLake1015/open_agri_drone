"""Reconcile guide counts with closed bores, tilted axes and adjacent cover clearances."""

import argparse
import json
from collections import Counter
from math import isclose
from pathlib import Path

from build123d import import_brep

from quiver.feature_stock import check_cylinders, parse
from quiver.inspection_review import write
from quiver.part_review import single_body

COUNT = {"2311": 16, "2312": 10, "2313": 2, "2321": 10, "2411": 16, "2412": 12}


def classify(key, bore):
    if isclose(bore.radius, 2, abs_tol=1e-6):
        if key == "2313" and bore.length < 5:
            return "aligned with 2312, exclude from insert count"
        if key == "2411" and bore.axis == "Z":
            return "aligned with 2313, exclude from insert count"
        return "candidate"
    if key == "2412" and isclose(bore.radius, 1.65, abs_tol=1e-6):
        return "different diameter, check Step 20 figure"
    return None


def analyze(stock, solids):
    loaded = {}
    for key in COUNT:
        body = single_body(import_brep(solids / (key + ".brep")))
        data = json.loads((stock / (key + ".json")).read_text())
        bores = {k: parse(v) for k, v in data["bores"].items()}
        check_cylinders(body, list(bores.values()))
        loaded[key] = body, bores
    records = []
    for key, (body, bores) in loaded.items():
        for label, bore in bores.items():
            state = classify(key, bore)
            if state is None:
                continue
            start, end = bore.start, bore.end
            mid = (start + end) * 0.5
            normal = (end - start).normalized()
            shield = []
            for item, pt, sign in (("start", start, -1), ("end", end, 1)):
                if body.is_inside(pt + normal * (sign * 0.05), tolerance=1e-6):
                    shield.append(item)
            peer = ""
            if state.startswith("aligned"):
                partner = {"2313": "2312", "2411": "2313"}[key]
                matches = [
                    tag
                    for tag, barrel in loaded[partner][1].items()
                    if barrel.axis == "Z" and (barrel.end - start).length < 0.001
                ]
                if len(matches) != 1:
                    raise ValueError(f"{key} {label} needs adjacent-axis review")
                peer = partner + " " + matches[0]
            m3 = 3.8 if key == "2311" else 5.7
            records.append(
                {
                    "part": key,
                    "feature": label,
                    "axis": bore.axis,
                    "x_mm": round(mid.X, 6),
                    "y_mm": round(mid.Y, 6),
                    "z_mm": round(mid.Z, 6),
                    "diameter_mm": round(2 * bore.radius, 6),
                    "length_mm": round(bore.length, 6),
                    "material_beyond": " ".join(shield) or "neither",
                    "candidate_delta_mm": round(bore.length - m3, 6)
                    if state == "candidate"
                    else "",
                    "peer": peer,
                    "role": state,
                }
            )
    counts = Counter(r["part"] for r in records if r["role"] == "candidate")
    return records, [
        {
            "part": key,
            "guide": n,
            "candidate_axes": counts[key],
            "unmatched": n - counts[key],
            "shorter": sum(
                r["part"] == key
                and r["role"] == "candidate"
                and r["candidate_delta_mm"] < 0
                for r in records
            ),
        }
        for key, n in COUNT.items()
    ]


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stock", type=Path)
    cli.add_argument("rebuilt", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    opt = cli.parse_args()
    records, counts = analyze(opt.stock, opt.rebuilt)
    opt.output.mkdir(parents=True)
    write(opt.output / "seats.csv", records)
    write(opt.output / "seat-counts.csv", counts)
