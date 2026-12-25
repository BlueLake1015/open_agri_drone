"""Replay the combined design records without KiCad, the simulator or the sparse solver."""

import argparse
import json
from hashlib import sha256
from itertools import product
from math import isclose

import numpy as np

from quiver.archive_sim import scenarios
from quiver.board_fit import write_csv
from quiver.combined import DEFAULT, recipes
from quiver.combined_limits import (
    DATA,
    ROOT,
    conflicts,
    margins,
    registration,
    skew,
    strap,
)
from quiver.firmware_compare import REFERENCE, decode
from quiver.inrush import cases
from quiver.network_review import read
from quiver.seat_contact import replay
from quiver.vector_review import vectors


def load(file):
    return json.loads(file.read_text())


def require(test, reason):
    if not test:
        raise ValueError(reason)


def contacts():
    for candidate, level, order in product(
        (0, 7), ("coarse", "medium", "fine"), (1, 2)
    ):
        if level == "fine" and order == 1:
            continue
        record = load(DATA / f"r{candidate}-{level}-{order}.json")
        c = np.array(record["compliance"])
        require(
            record["level"] == level
            and record["order"] == order
            and record["error_n"] < 1e-7
            and record["status"] == "HOLD",
            "unexpected matrix provenance",
        )
        require(
            c.shape == (39, 39)
            and np.allclose(c, c.T, atol=1e-10)
            and np.isfinite(c).all(),
            "invalid influence matrix",
        )
        np.linalg.cholesky(c)
        for actual, stored in zip(replay(c), record["rows"], strict=True):
            for key, val in actual.items():
                require(
                    isclose(val, stored[key], abs_tol=1e-9)
                    if type(val) == float
                    else val == stored[key],
                    "contact solution changed",
                )
            yield dict(candidate=candidate, level=level, order=order, **stored)


def firmware():
    standby = load(DATA / "standby.json")
    require(
        standby["host_sha256"] == load(ROOT / "offline/trials.json")["host_sha256"],
        "host revision",
    )
    archive = list(scenarios())
    for (i, model), row in zip(
        product(range(8), ("x", "quad")), standby["cases"], strict=True
    ):
        overlays, expected = archive[i]
        require(
            row["case"] == i
            and row["model"] == model
            and row["overlays"] == overlays
            and row["armed"] is False
            and row["standby"] is True
            and row["dropped"]
            >= row["matched"]
            == row["requested"]
            == len(expected) + 2
            and not row["missing"]
            and not row["different"],
            "incomplete disarmed trial",
        )
    p = load(REFERENCE)
    raw = decode(p, "image", p["image_maxsize"])
    require(
        load(DATA / "vectors.json")
        == dict(
            **vectors(raw),
            reset_symbols=["Reset_Handler"],
            image=sha256(raw).hexdigest(),
            status="HOLD",
        ),
        "startup evidence",
    )
    sites = read(DATA / "consumers.csv")
    rev = load(ROOT / "firmware.json")["reported_revision"]
    require(
        len(sites) == 39
        and {r["field"] for r in sites}
        == {r["field"] for r in read(ROOT / "handover/firmware.csv")}
        and all(rev in r["url"] for r in sites),
        "decision evidence",
    )
    return sum(r["matched"] for r in standby["cases"])


def assembly():
    summary = load(DATA / "summary.json")
    report = load(DATA / "comparison.json")
    config, paths = recipes(DEFAULT)
    require(
        report["profile"] == config
        and report["inputs"] == {k: load(v) for k, v in paths.items()},
        "geometry inputs changed",
    )
    require(
        report["layout"] == load(ROOT / "battery-edge/board.json")["layout_sha256"]
        and report["main"]["layout_sha256"]
        == load(ROOT / "digital/landing.json")["layout_sha256"],
        "board inputs changed",
    )
    require(
        report["main"]["solids"] == 233 and len(report["main"]["components"]) == 7,
        "placement inventory",
    )
    pairs = read(DATA / "pairs.csv")
    require(
        summary["instances"] == 81
        and summary["instance_pairs"] == 3240
        and summary["incomplete"] == 0
        and summary["overlaps"] == 1
        and len(pairs) == summary["candidates"] == 3240 - summary["separated"],
        "incomplete assembly",
    )
    (hit,) = [p for p in pairs if p["overlap"] == "True"]
    require(
        hit["left"].startswith("3320_")
        and hit["right"].startswith("3410_")
        and all(p["invalid_pairs"] == p["failed_pairs"] == "0" for p in pairs),
        "unexpected interference",
    )
    regions = read(DATA / "regions.csv")
    require(
        len(regions) == 17
        and all(
            r["left"] == hit["left"] and r["right"] == hit["right"] for r in regions
        )
        and isclose(
            sum(float(r["volume_mm3"]) for r in regions),
            float(hit["overlap_sum_mm3"]),
            abs_tol=1e-6,
        ),
        "overlap volume",
    )
    for seat, base in zip(
        read(DATA / "seating.csv"),
        read(ROOT / "digital/seven-seating.csv"),
        strict=True,
    ):
        require(abs(float(seat.pop("residual_mm"))) < 1e-8, "seat offset")
        base.pop("residual_mm")
        require(seat == base, "registration changed")
    require(
        not report["new"]
        and len(report["cleared"]) == 2
        and report["status"] == "HOLD",
        "unexpected candidate change",
    )
    rejected = read(DATA / "rejected-regions.csv")
    camera = [
        r
        for r in rejected
        if r["left"].startswith("2321_") and r["right"].startswith("3270_")
    ]
    require(
        len(camera) == 2
        and isclose(
            sum(float(r["volume_mm3"]) for r in camera), 134.1575434, abs_tol=1e-6
        ),
        "camera control changed",
    )
    for p in read(DATA / "pockets.csv"):
        require(
            isclose(float(p["remaining_mm"]) + float(p["depth_mm"]), 7.203),
            "pocket floor mismatch",
        )
    for p in read(DATA / "cables.csv"):
        require(
            float(p["overlap_mm3"]) > 0
            and "1111_upper_plate" in p["obstacles"]
            and isclose(
                float(p["span_mm"]) + float(p["cut_minus_span_mm"]), 56, abs_tol=0.00001
            ),
            "wire trial mismatch",
        )
    tray = load(DATA / "tray.json")
    require(
        tray["profile"] == load(DEFAULT.with_name("backup-tray.json"))
        and tray["neighbors"] == 223
        and tray["overlap_mm3"] == {},
        "tray fit",
    )
    require(
        len(read(DATA / "bores.csv")) == 65
        and len(read(DATA / "pockets.csv")) == 3
        and len(read(DATA / "cables.csv")) == 20,
        "drawing records",
    )
    return summary


def verify(collect=False):
    for generate in (contacts, registration, margins, skew, strap, conflicts):
        rows = list(generate())
        path = DATA / (generate.__name__ + ".csv")
        if collect:
            write_csv(path, rows)
        for actual, expected in zip(read(path), rows, strict=True):
            require(set(actual) == set(expected), "changed columns")
            for key, val in expected.items():
                require(
                    isclose(float(actual[key]), val, abs_tol=1e-7)
                    if type(val) == float
                    else actual[key] == str(val),
                    f"changed {path.name} {key}",
                )
    for result, expected in zip(read(DATA / "charge.csv"), cases(), strict=True):
        require(
            0 <= float(result["peak_error_v"]) < 1e-4
            and all(
                isclose(float(result[k]), v, rel_tol=1e-9)
                if k != "ref"
                else result[k] == v
                for k, v in expected.items()
            ),
            "inrush case",
        )
    print("Standby matches", firmware())
    print("Combined trial HOLD", assembly())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--collect",
        action="store_true",
        help="refresh derived tables from recorded study inputs",
    )
    verify(cli.parse_args().collect)
