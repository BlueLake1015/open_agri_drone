"""Reconcile both battery scans and replay the installed trial records without external tools."""

import argparse
import json
from collections import defaultdict
from itertools import combinations, product
from math import isclose, isfinite

import numpy as np

from quiver.archive_sim import scenarios
from quiver.board_fit import write_csv
from quiver.combined_review import load, require
from quiver.exit_paths import DEFAULT, ROOT, controls, metrics
from quiver.network_review import read
from quiver.plug_fit import SITES, WIDTH, adjust
from quiver.seat_contact import replay
from quiver.trial_distribution import study

DATA = ROOT / "installed"


def battery():
    columns = read(ROOT / "battery-bay/contacts.csv")
    direct = read(ROOT / "combined/regions.csv")
    meshes = read(ROOT / "battery-edge/mesh.csv")
    for level in (0.01, 0.003, 0.001, 0.0004):
        pending = direct.copy()
        pairs = set(product([82, 146, 147, 148, 166], [17, 18]))
        contacts = set()
        for row in meshes:
            if float(row["deflection_mm"]) != level:
                continue
            i, j = int(row["board_solid"]), int(row["pack_solid"])
            pairs.remove((i, j))
            labels = row["labels"].split("|") if row["labels"] else []
            volumes = [float(v) for v in row["volumes_mm3"].split("|") if v]
            require(
                len(volumes) == int(row["pieces"])
                and isclose(sum(volumes), float(row["overlap_mm3"]), abs_tol=1e-6),
                "mesh decomposition",
            )
            group = sorted(
                [
                    r
                    for r in pending
                    if int(r["left_solid"]) == i and int(r["right_solid"]) == j
                ],
                key=lambda r: float(r["xmin_mm"]),
            )
            for index, (label, v) in enumerate(zip(labels, volumes, strict=True)):
                if label == "guide":
                    label = f"Guide {i}/{j}/{index + 1}"
                    hits = [group[index]]
                else:
                    (column,) = [
                        r
                        for r in columns
                        if r["reference"] + " " + r["pin"] == label
                        and int(r["board_solid"]) == i
                    ]
                    x = float(column["plot_x_mm"])
                    hits = [
                        r
                        for r in group
                        if float(r["xmin_mm"]) < x < float(r["xmax_mm"])
                    ]
                require(
                    label not in contacts and v > 0 and len(hits) <= 1,
                    "ambiguous battery contact",
                )
                contacts.add(label)
                if hits:
                    pending.remove(hits[0])
                yield {
                    "deflection_mm": level,
                    "contact": label,
                    "mesh_mm3": v,
                    "standard_mm3": hits[0]["volume_mm3"] if hits else "",
                    "finding": "both" if hits else "mesh only",
                }
        require(not pairs and not pending and len(contacts) == 18, "battery coverage")


def returns():
    signals = read(ROOT / "combined/signals.csv")
    vias = read(DATA / "transitions.csv")
    groups = defaultdict(list)
    for row in read(DATA / "ground.csv"):
        groups[row["board"], row["net"]].append(row)
    for pair in signals:
        for pol in ("plus", "minus"):
            key, name = pair["board"], pair[pol]
            holes = [
                float(v["nearest_gnd_via_mm"])
                for v in vias
                if (v["board"], v["net"]) == (key, name)
            ]
            require(
                len(holes) == int(pair[pol + "_vias"])
                and all(0 <= v < 1000 for v in holes),
                "via coverage",
            )
            lines = groups.pop((key, name))
            lengths = []
            require(len(lines) == 2 * len(pair[pol + "_layers"].split()), "layer count")
            for pitch in (0.2, 0.05):
                items = [r for r in lines if float(r["max_pitch_mm"]) == pitch]
                require(
                    sorted(r["layer"] for r in items) == pair[pol + "_layers"].split(),
                    "missing signal layers",
                )
                for t in items:
                    require(
                        0
                        <= float(t["no_adjacent_fill_mm"])
                        <= float(t["trace_mm"]) + 1e-6
                        and 0
                        < float(t["trace_mm"])
                        <= int(t["samples"]) * pitch + 1e-6,
                        "invalid samples",
                    )
                total = sum(float(t["trace_mm"]) for t in items)
                require(abs(total - float(pair[pol + "_mm"])) < 1e-5, "length mismatch")
                lengths.append(sum(float(t["no_adjacent_fill_mm"]) for t in items))
            yield {
                "board": key,
                "net": name,
                "trace_mm": round(total, 6),
                "no_adjacent_fill_mm": round(lengths[1], 6),
                "percent": round(lengths[1] * 100 / total, 3),
                "fine_minus_coarse_mm": round(lengths[1] - lengths[0], 6),
                "via_count": len(holes),
                "farthest_nearest_gnd_via_mm": max(holes),
            }
    require(not groups and len(vias) == 101, "extra ground records")


def pockets():
    for level in ("coarse", "medium", "fine"):
        record = load(DATA / f"p-{level}.json")
        c = np.array(record["compliance"])
        require(
            record["status"] == "HOLD"
            and record["level"] == level
            and record["order"] == 2
            and 0 <= record["error_n"] < 1e-7
            and c.shape == (39, 39)
            and np.isfinite(c).all()
            and np.allclose(c, c.T, atol=1e-10),
            "invalid pocket compliance",
        )
        np.linalg.cholesky(c)
        before = load(ROOT / f"combined/r7-{level}-2.json")["rows"]
        for row, stored, old in zip(replay(c), record["rows"], before, strict=True):
            for k, v in row.items():
                require(
                    isclose(stored[k], v, abs_tol=1e-9)
                    if type(v) == float
                    else stored[k] == v,
                    "pocket replay",
                )
            require(
                all(old[k] == row[k] for k in ("preload_n", "force_n", "load")),
                "mixed load cases",
            )
            yield dict(
                level=level,
                **stored,
                original_travel_mm=old["travel_mm"],
                delta_mm=stored["travel_mm"] - old["travel_mm"],
                delta_open=stored["open_points"] - old["open_points"],
            )


def restarts(record):
    cases = list(scenarios())
    require(
        record["host_sha256"] == load(ROOT / "offline/trials.json")["host_sha256"]
        and record["status"] == "HOLD",
        "unknown host",
    )
    for (i, phase), row in zip(
        product(range(8), ("fresh", "restart", "base")), record["rows"], strict=True
    ):
        overlays, expected = cases[i]
        n = len(cases[0][1] if phase == "base" else expected)
        require(
            row["case"] == i
            and row["overlays"] == overlays
            and row["phase"] == phase
            and row["storage_bytes"] == 16384
            and row["armed"] is False
            and row["standby"] is True
            and not row["type_changes"]
            and row["requested"] == row["matched"] == n
            and not row["missing"]
            and not row["different"],
            "reboot comparison failed",
        )
        if phase == "base":
            x = row["removed_overlays"]
            removed = expected.keys() - cases[0][1].keys()
            require(
                x["requested"]
                == len(removed)
                == x["matched"] + len(x["missing"]) + len(x["different"])
                and set(x["missing"]) | x["different"].keys() <= removed
                and not set(x["missing"]) & x["different"].keys(),
                "removed overlay inventory",
            )
            for k, v in x["different"].items():
                require(
                    v["archived"] == expected[k]
                    and isfinite(v["observed"])
                    and not isclose(
                        v["observed"], expected[k], rel_tol=1e-6, abs_tol=1e-9
                    ),
                    "removed value mismatch",
                )


def wires(depth):
    folder = DATA / f"depth-{depth}"
    profile = load(folder / "recipe.json")
    require(profile == adjust(load(DEFAULT), depth), "exit recipe changed")
    plugs = [r for r in read(DATA / "plugs.csv") if int(r["depth_mm"]) == depth]
    sources = {(r["id"], r["end"]): r for r in read(ROOT / "harness-terminals.csv")}
    for site, plug in zip(SITES, plugs, strict=True):
        expected = sources[site]
        require(
            (plug["harness"], plug["end"]) == site
            and plug["plug"] == expected["plug"]
            and plug["source"] == expected["source"]
            and float(plug["width_mm"]) == WIDTH[plug["plug"]]
            and json.loads(plug["clashes"]) == {},
            "plug envelope",
        )
    obstacles = read(folder / "obstacles.csv")
    summary = load(folder / "summary.json")
    require(
        summary["instances"] == 81
        and summary["solids"] == 938
        and summary["candidates"] == len(obstacles) == {3: 76, 5: 79, 7: 83}[depth]
        and len({(r["path"], r["instance"], r["solid"]) for r in obstacles})
        == len(obstacles)
        and summary["status"] == "HOLD",
        "incomplete screening",
    )
    rows = read(folder / "paths.csv")
    gaps = read(folder / "separation.csv")
    radius = profile["radius_mm"]
    require(
        len(rows) == 10 and len(gaps) == 45 and len(plugs) == 4,
        "incomplete wire inventory",
    )
    for (wire, plug), record in zip(
        product(rows, plugs), read(DATA / f"wire-boxes-{depth}.csv"), strict=True
    ):
        require(
            record["path"] == wire["path"]
            and record["box"] == plug["harness"] + "-" + plug["end"]
            and int(record["depth_mm"]) == depth
            and float(record["overlap_mm3"]) == 0,
            "plug interference",
        )
        if wire["path"].startswith(plug["harness"]):
            point = json.loads(wire["controls_mm"])[0 if plug["end"] == "A" else -1]
            delta = np.array(point) - [float(plug["exit_" + k + "_mm"]) for k in "xyz"]
            offset = float(record["offset_mm"])
            require(
                abs(np.linalg.norm(delta) - offset) < 2e-6
                and offset + radius <= float(plug["width_mm"]) / 2,
                "exit position",
            )
        else:
            require(not record["offset_mm"], "unexpected wire assignment")
    for (a, b), gap in zip(combinations(rows, 2), gaps, strict=True):
        require(
            (gap["first"], gap["second"]) == (a["path"], b["path"])
            and float(gap["margin_mm"]) > 0
            and abs(float(gap["axis_mm"]) - 2 * radius - float(gap["margin_mm"]))
            < 2e-6,
            "wire pair discrepancy",
        )
    for row, entry in zip(rows, read(ROOT / "combined/endpoints.csv"), strict=True):
        name = entry["id"] + "-" + entry["wire"]
        p = controls(entry, profile)
        distances = [float(r["axis_mm"]) for r in obstacles if r["path"] == name]
        margin = min(
            float(r["margin_mm"]) for r in gaps if name in (r["first"], r["second"])
        )
        from scipy.interpolate import BPoly

        c = BPoly(p[:, None, :], [0, 1])
        length = np.linalg.norm(
            np.diff(c(np.linspace(0, 1, 4001)), axis=0), axis=1
        ).sum()
        require(
            row["path"] == name
            and np.allclose(p, json.loads(row["controls_mm"]), rtol=0, atol=1e-8)
            and abs(length - float(row["length_mm"])) < 1e-4
            and metrics(p) == float(row["sampled_bend_mm"])
            and margin == float(row["wire_margin_mm"])
            and distances
            and all(isfinite(d) and d > radius for d in distances)
            and min(3, min(distances)) - radius == float(row["solid_margin_floor_mm"]),
            "wire screen mismatch",
        )


def verify(collect=False):
    for generate in (returns, battery, pockets):
        rows = list(generate())
        path = DATA / (generate.__name__ + ".csv")
        if collect:
            write_csv(path, rows)
        for actual, stored in zip(rows, read(path), strict=True):
            require(
                {k: str(v) for k, v in actual.items()} == stored, "changed " + str(path)
            )
    cap = read(DATA / "cap.csv")
    sites = {
        r["feature"]: r
        for r in read(ROOT / "offline/seats.csv")
        if r["part"] == "2412" and r["axis"] == "Z"
    }
    for (site, washer), row in zip(product(sites, (0.4, 0.5, 0.6)), cap, strict=True):
        require(
            row["feature"] == site
            and row["x_mm"] == sites[site]["x_mm"]
            and row["y_mm"] == sites[site]["y_mm"]
            and float(row["washer_mm"]) == washer
            and isclose(float(row["reach_mm"]), 8 - washer - float(row["cap_mm"]))
            and float(row["insert_excess_mm"]) == 1.05
            and all(
                float(row[k]) == 0
                for k in (
                    "offset_mm",
                    "cap_shaft_mm3",
                    "cap_washer_mm3",
                    "sensor_shaft_mm3",
                )
            ),
            "cap stack",
        )
    restarts(load(DATA / "restart.json"))
    require(len(read(DATA / "plugs.csv")) == 12, "unexpected plug count")
    for depth in (3, 5, 7):
        wires(depth)
    mass = load(DATA / "distribution.json")
    for trial, expected in zip(study(mass["prints"]), mass["scenarios"], strict=True):
        require(trial == expected, "trial mass changed")
    print(
        "Installed review HOLD. 30 wire probes, 12 cap stacks, 72 pocket cases, 32 nets, 24 host starts."
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--collect",
        action="store_true",
        help="refresh derived tables from recorded evidence",
    )
    verify(cli.parse_args().collect)
