"""Replay the two independent 3320 artwork trials from the recorded data."""

import argparse
import gzip
import json
from collections import Counter
from hashlib import sha256
from itertools import product
from math import dist, isclose

import numpy as np

from quiver.battery_routing import PROFILE, SOURCE, artwork
from quiver.board_fit import write_csv
from quiver.board_review import count_findings
from quiver.board_spacing import merge_zones
from quiver.combined_limits import ROOT
from quiver.combined_review import load, require
from quiver.network_review import read
from quiver.routing_contacts import cases, response
from quiver.routing_extract import NET

DATA = ROOT / "routing"
VARIANTS = ("inset", "linked")


def measured(key):
    folder = DATA / key
    spec = load(PROFILE)
    source = artwork(SOURCE.read_bytes(), spec, link=key == "linked")
    text = merge_zones(
        source, gzip.decompress((folder / "fills.gz").read_bytes()).decode()
    )
    record = load(folder / "board.json")
    original = load(ROOT / "battery-edge/board.json")
    require(
        record["source_sha256"] == original["source_sha256"]
        and record["variant"] == key
        and sha256(text.encode()).hexdigest() == record["layout_sha256"]
        and record["status"] == "HOLD",
        "routing revision",
    )
    require(
        record["connectivity"] == original["connectivity"]
        and record["counts"] == [78, 9, "634", "6"]
        and record["drills"]["NPTH"] == original["drills"]["NPTH"]
        and record["drills"]["PTH"]["hits"] == 634,
        "board inventory",
    )
    for kind in ("erc", "drc"):
        report = load(folder / f"{kind}.json")
        require(
            report["kicad_version"] == record["version"]
            and not count_findings(report, kind),
            "KiCad check failed",
        )
    return text


def bounds():
    corners = read(DATA / "corners.csv")
    require(
        len(corners) == 4
        and {(r["side"], r["thickness_mm"]) for r in corners}
        == set(product(("left", "right"), ("1.51", "1.6"))),
        "corner inventory",
    )
    for row in corners:
        side = row["side"]
        require(
            [float(row["width_mm"]), float(row["depth_mm"])]
            == load(PROFILE)[side + "_cut_mm"],
            "unexpected outline",
        )
        require(
            isclose(
                dist(json.loads(row["board_xyz_mm"]), json.loads(row["pack_xyz_mm"])),
                float(row["face_to_pack_mm"]),
                abs_tol=2e-7,
            ),
            "closest-point mismatch",
        )
        require(
            isclose(
                float(row["routed_mm"]) - 0.495,
                float(row["above_rule_mm"]),
                abs_tol=1e-7,
            ),
            "edge allowance",
        )
        for r in read(ROOT / "combined/margins.csv"):
            if r["side"] != side:
                continue
            # Reuse the same installation-error scenarios about the aircraft origin.
            motion = float(r["translation_mm"]) + 2 * np.hypot(86.1, 151.75) * np.sin(
                np.radians(float(r["yaw_deg"])) / 2
            )
            outline = float(r["edge_mm"])
            yield dict(
                thickness_mm=row["thickness_mm"],
                **(
                    r
                    | {
                        "pack_bound_mm": round(
                            float(row["face_to_pack_mm"]) - motion - outline, 7
                        ),
                        "copper_bound_mm": round(
                            float(row["above_rule_mm"])
                            - outline
                            - float(r["registration_mm"]),
                            7,
                        ),
                    }
                ),
            )


def signals():
    for key in VARIANTS:
        folder = DATA / key
        rows = read(folder / "ground.csv")
        vias = read(folder / "vias.csv")
        require(len(vias) == 3 and len(rows) == 8, "missing CAN data")
        for net in ("/CAN_H", "/CAN_L"):
            parts = [r for r in rows if r["max_pitch_mm"] == "0.05" and r["net"] == net]
            require({r["layer"] for r in parts} == {"F.Cu", "B.Cu"}, "CAN geometry")
            length = sum(float(r["trace_mm"]) for r in parts)
            gap = sum(float(r["no_adjacent_fill_mm"]) for r in parts)
            require(0 < gap < length, "invalid coverage")
            values = []
            for via in vias:
                if via["net"] != net:
                    continue
                position = [float(via[a + "_mm"]) for a in "xy"]
                v = min(dist(position, p) for p in load(PROFILE)["ground_vias_mm"])
                require(
                    isclose(v, float(via["nearest_gnd_via_mm"]), abs_tol=0.000001),
                    "ground via mismatch",
                )
                values.append(v)
            yield {
                "variant": key,
                "net": net,
                "length_mm": round(length, 7),
                "uncovered_mm": round(gap, 7),
                "uncovered_pct": round(100 * gap / length, 4),
                "max_nearest_mm": round(max(values), 6),
            }


def inspect_boards():
    require(load(PROFILE) == load(DATA / "recipe.json"), "recorded settings changed")
    for k in VARIANTS:
        measured(k)
        artwork_data = load(DATA / k / "power.json")
        sheets = artwork_data["polygons"]
        require(
            len(sheets) == 4
            and len(artwork_data["holes"]) == 110
            and len(artwork_data["pads"]) == 120,
            "J8 copper data",
        )
        for layer, points in zip(
            ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"], sheets, strict=True
        ):
            (area,) = [
                float(r["area_mm2"])
                for r in read(DATA / k / "zones.csv")
                if r["layer"] == layer and r["net"] == NET
            ]
            x, y = np.array(points).T
            require(
                isclose(
                    0.5 * abs(x @ np.roll(y, 1) - y @ np.roll(x, 1)), area, abs_tol=1e-6
                ),
                "fill area mismatch",
            )
    require(
        load(DATA / "inset/board.json")["drills"]
        == load(DATA / "linked/board.json")["drills"],
        "variant drill programs differ",
    )
    openings = read(DATA / "openings.csv")
    require(
        Counter(r["kind"] for r in openings) == {"PTH": 634, "NPTH": 6, "edge": 7},
        "opening count",
    )
    reports = load(DATA / "geometry.json")
    require(set(reports) == set(VARIANTS), "missing exchange check")
    for report in reports.values():
        require(
            report["drilled"]["count"] == len(openings)
            and report["drilled"]["max_axis_error_mm"] < 0.000501
            and report["exchange"]["status"] == "match"
            and report["substrate"]["count"] == 161,
            "STEP mismatch",
        )
    expected = {
        r["instance"]
        for r in read(ROOT / "desk/units.csv")
        if not r["instance"].startswith("3320")
    }
    external = read(DATA / "external.csv")
    require(
        len(external) == 160
        and {(r["thickness_mm"], r["instance"]) for r in external}
        == set(product(("1.51", "1.6"), expected))
        and all(float(r["overlap_mm3"]) == 0 for r in external),
        "external overlap",
    )


def sheet_records():
    matrix = load(DATA / "ports.json")
    direct = read(DATA / "sheets.csv")
    lookup = {(r["variant"], r["terminals"], float(r["pitch_mm"])): r for r in direct}
    keys = set(product(VARIANTS, ("all", "front"), (0.2, 0.125, 0.1, 0.08, 0.0625)))
    require(
        len(direct) == len(keys) and lookup.keys() == keys, "missing direct solutions"
    )
    for row in direct:
        require(
            float(row["plating_um"]) == 20
            and 0 <= float(row["balance"]) < 1e-7
            and float(row["squares"]) > 0
            and abs(sum(float(row[f"P{k}_fraction"]) for k in range(1, 6)) - 1) < 1e-7,
            "current balance",
        )
    check = set(product(VARIANTS, ("all", "front"), (0.1, 0.0625)))
    for m in matrix:
        idx = m["variant"], m["terminals"], m["pitch_mm"]
        check.remove(idx)
        row = lookup[idx]
        r, shares = response(m["matrix"], np.zeros(5))
        require(
            m["dofs"] == int(row["nodes"])
            and 0 <= m["residual"] < 1e-8
            and isclose(r, float(row["squares"]), abs_tol=1e-8)
            and np.allclose(
                shares,
                [float(row[f"P{k}_fraction"]) for k in range(1, 6)],
                rtol=0,
                atol=1e-8,
            ),
            "reduction differs from direct solve",
        )
    require(not check, "missing matrices")
    return matrix


def verify(collect=False):
    inspect_boards()
    for name, rows in [
        ("bounds", bounds()),
        ("signals", signals()),
        ("contacts", cases(sheet_records())),
    ]:
        values = list(rows)
        path = DATA / f"{name}.csv"
        if collect:
            write_csv(path, values)
        for actual, record in zip(values, read(path), strict=True):
            require(
                {k: str(v) for k, v in actual.items()} == record,
                f"{name} evidence differs",
            )
    print(
        "3320 routing study HOLD. Two projects, 647 openings, 160 external checks, 200 contact scenarios."
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--collect", action="store_true", help="refresh derived tables only"
    )
    verify(cli.parse_args().collect)
