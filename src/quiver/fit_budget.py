"""One-sided worst-case fit budgets and printable dimension registers."""

import argparse
from collections import defaultdict
from decimal import Decimal
from html import escape
from pathlib import Path

from quiver.desk_records import DESK
from quiver.inspection_review import number, review, write
from quiver.network_review import read

TERMS = (
    "first_part_mm",
    "second_part_mm",
    "mounting_mm",
    "thermal_mm",
    "required_gap_mm",
)


def template():
    original = {}
    for row in read(DESK / "gaps.csv"):
        key = row["left"], row["right"]
        if original.setdefault(key, row["nominal_gap_mm"]) != row["nominal_gap_mm"]:
            raise ValueError("inconsistent nominal")
    for (first, second), gap in original.items():
        yield {
            "profile": "clearance-study",
            "first": first,
            "second": second,
            "gap_mm": gap,
        }
    for row in read(DESK.parent / "handover/margin.csv"):
        first, second = row["adjacent"], row["part"]
        if original[first, second] != row["before_mm"]:
            raise ValueError("changed reference")
        yield {
            "profile": "margin-study",
            "first": first,
            "second": second,
            "gap_mm": row["after_mm"],
        }


def forms():
    for row in template():
        yield {**row, **dict.fromkeys((*TERMS, "basis", "reviewer"), "")}


def evaluate(rows):
    for ref, actual in zip(forms(), rows, strict=True):
        if set(ref) != set(actual) or any(
            v is None or v != v.strip() or (ref[k] and v != ref[k])
            for k, v in actual.items()
        ):
            raise ValueError("unexpected fit record")
        total = sum((number(actual[k]) for k in TERMS if actual[k]), Decimal(0))
        available = number(ref["gap_mm"]) - total
        missing = [k for k in (*TERMS, "basis", "reviewer") if not actual[k]]
        if missing:
            state = "missing basis or limits"
        elif not number(ref["gap_mm"]):
            state = "contact, review compression separately"
        elif available > 0:
            state = "positive under submitted limits"
        else:
            state = "insufficient margin"
        yield dict(
            **actual,
            residual_mm="" if missing else available,
            missing=" ".join(missing),
            finding=state,
            status="HOLD",
        )


def registers(features, folder):
    """Drawing coordinates are per local part or named beam face, never assembly axes."""
    groups = defaultdict(list)
    for row in features:
        key = (
            row["feature_id"].split("/")[0]
            if row["feature"] == "face diameter"
            else row["id"]
        )
        groups[key].append(row)
    folder.mkdir()
    for part, rows in groups.items():
        for page, start in enumerate(range(0, len(rows), 20), 1):
            title = "BEAM FACE" if "_" in part else "LOCAL CAD"
            svg = [
                '<svg xmlns="http://www.w3.org/2000/svg" width="1180" height="850" viewBox="0 0 1180 850">',
                '<rect width="1180" height="850" fill="white"/><g font-family="sans-serif" fill="#132f40">',
                '<text x="42" y="46" font-size="16" letter-spacing="3">QUIVER   /   PT3     +     DIMENSIONS</text>',
                f'<text x="42" y="90" font-size="26">{part}  ·  {title}  ·  mm  /  {page}</text>',
                '<text x="1130" y="46" text-anchor="end" fill="#aa421b">HOLD   /   REVIEW ONLY</text>',
            ]

            def line(y, values, weight, svg=svg):
                for x, value in zip(
                    (44, 300, 454, 523, 624, 731, 831, 939, 1045), values, strict=True
                ):
                    svg.append(
                        f'<text x="{x}" y="{y}" font-size="15" font-weight="{weight}">{escape(value)}</text>'
                    )

            line(
                140,
                [
                    "Feature",
                    "Dimension",
                    "Axis",
                    "X",
                    "Y",
                    "Z",
                    "Nominal",
                    "Lower",
                    "Upper",
                ],
                "bold",
            )
            for i, r in enumerate(rows[start : start + 20]):
                y = 171 + i * 30
                if i % 2 == 0:
                    svg.append(
                        f'<rect x="34" y="{y - 20}" width="1110" height="27" fill="#eff6f5"/>'
                    )
                limits = ["pending", "pending"]
                if r["basis"].strip() and r["plus_tol_mm"] and r["minus_tol_mm"]:
                    v = number(r["nominal_mm"])
                    limits = [
                        str(v - number(r["minus_tol_mm"])),
                        str(v + number(r["plus_tol_mm"])),
                    ]
                coords = [r[c + "_mm"] or "—" for c in "xyz"]
                line(
                    y,
                    [
                        r["feature_id"],
                        r["feature"],
                        r["axis"],
                        *coords,
                        r["nominal_mm"],
                        *limits,
                    ],
                    "normal",
                )
            svg.append(
                '<text x="44" y="800" font-size="15">Coordinates locate the first bore rim or the face circle. Axes and signs are local to the source view.</text>'
            )
            svg.append(
                '<text x="44" y="827" font-size="15">Confirm datums, units and process. Limits require a supplied tolerance basis. No manufacturing approval.</text></g></svg>'
            )
            (folder / f"{part}-dimensions-{page}.svg").write_text("\n".join(svg) + "\n")


def features():
    for r in read(DESK / "bores.csv"):
        for dimension in ("diameter", "depth"):
            yield {
                "id": r["part"],
                "feature_id": r["feature"] + "/" + dimension,
                "feature": dimension,
                "axis": r["axis"],
                "nominal_mm": r[dimension + "_mm"],
                "x_mm": r["start_x_mm"],
                "y_mm": r["start_y_mm"],
                "z_mm": r["start_z_mm"],
            }
    for i, r in enumerate(read(DESK / "beam-circles.csv"), 1):
        yield {
            "id": r["face"][:4],
            "feature_id": r["face"] + "/" + str(i),
            "feature": "face diameter",
            "axis": r["face"][5:],
            "nominal_mm": r["diameter_mm"],
            "x_mm": r["x_mm"],
            "y_mm": r["y_mm"],
            "z_mm": "",
        }


def dimensions():
    from quiver.inspection_review import FIELDS

    return [{**r, "copy": "design", **dict.fromkeys(FIELDS, "")} for r in features()]


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("returned", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    opt = cli.parse_args()
    rows = read(opt.returned / "features.csv")
    checks = review(dimensions(), rows, None)
    margins = list(evaluate(read(opt.returned / "fit.csv")))
    opt.output.mkdir(parents=True)
    write(opt.output / "fit.csv", margins)
    write(opt.output / "dimensions.csv", checks)
    registers(rows, opt.output / "drawings")
