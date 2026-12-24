"""Replay PT3 offline design comparisons and check evidence before desktop packaging."""

import argparse
import json
import re
from collections import defaultdict
from hashlib import sha256
from itertools import product
from pathlib import Path

import numpy as np

from quiver.archive_sim import scenarios
from quiver.board_fit import write_csv
from quiver.bom import REPO_ROOT
from quiver.firmware_compare import REFERENCE, decode
from quiver.gnss_bridge import PROFILE
from quiver.harness_faults import trials
from quiver.mass_box import DEFAULT, bounds
from quiver.network_review import read
from quiver.rail_transient import DATA, RATINGS, heat_cases, routes, transient
from quiver.rib_sweep import recipes
from quiver.startup_check import COUNT, START, constructors

PROFILES = REPO_ROOT / "profiles"
BAY_CASES = [
    (0, level, p) for level, p in product(("coarse", "medium"), (0.1, 1, 5))
] + [(7, l, 1) for l in ("coarse", "medium")]
RIB_CASES = [("coarse", i) for i in range(13)] + list(
    product(("medium", "fine"), (7, 12))
)


def load(path):
    return json.loads(path.read_text())


def require(test, reason):
    if not test:
        raise ValueError(reason)


def check_table(path, expected):
    rows = read(path)
    for row, ref in zip(rows, expected, strict=True):
        require(row.keys() == ref.keys(), f"changed columns in {path}")
        for key, value in ref.items():
            if isinstance(value, str):
                ok = row[key] == value
            else:
                ok = np.isclose(float(row[key]), value, rtol=1e-7, atol=1e-10)
            require(ok, f"stale {path} {key}")


def mechanical():
    for candidate, level, p in BAY_CASES:
        case = load(
            DATA / (f"n-{level}-{p}.json" if not candidate else f"seven-{level}.json")
        )
        require(
            (case["status"], case["level"], case["preload_n"]) == ("HOLD", level, p),
            "inconsistent joint model",
        )
        require(
            case["elements"] > case["nodes"] > 0 and case["mode_error"] < 1e-5,
            "bad mesh or modes",
        )
        modes = case["modes_hz"]
        require(
            len(modes) == 5 and min(modes) > 0 and sorted(modes) == modes,
            "invalid frequencies",
        )
        for (name, force), r in zip(
            product(("floor", "tab"), (0.05, 0.25, 0.5, 1.0)), case["rows"], strict=True
        ):
            bolts, seats = r["bolt_n"], r["seat_n"]
            require(
                (r["load"], r["force_n"]) == (name, force)
                and len(bolts) == len(seats) == 4
                and min(bolts + seats) >= 0
                and r["min_det"] > 0
                and 0 <= r["residual_n"] < 2e-8
                and 0 <= r["open_points"] <= 16
                and 0 < r["p3_mpa"] <= r["p5_mpa"]
                and r["initial_mm_n"] > 0
                and r["travel_mm"] > 0,
                "invalid equilibrium record",
            )
            require(
                abs(sum(bolts) - sum(seats) - (force if name == "tab" else 0)) < 1e-6,
                "cover force mismatch",
            )
            loaded = ""
            if force == 1:
                require(
                    r["mode_error"] < 1e-5
                    and len(r["loaded_modes_hz"]) == 5
                    and min(r["loaded_modes_hz"]) > 0,
                    "invalid tangent modes",
                )
                loaded = r["loaded_modes_hz"][0]
            yield {
                "candidate": candidate,
                "level": level,
                "preload_n": p,
                "load": name,
                "force_n": force,
                "travel_mm": r["travel_mm"],
                "initial_mm_n": r["initial_mm_n"],
                "change_pct": 100 * (r["travel_mm"] / force / r["initial_mm_n"] - 1),
                "first_hz": modes[0],
                "loaded_hz": loaded,
                "open_points": r["open_points"],
                "max_bolt_n": max(bolts),
                "min_seat_n": min(seats),
                "p3_mpa": r["p3_mpa"],
                "p5_mpa": r["p5_mpa"],
            }


def cycle_screen(rows):
    # Relative power sums for a hypothetical block of independent zero-to-peak cycles.
    for design, level, p in BAY_CASES:
        for load, n in product(("floor", "tab"), (3, 5)):
            cases = [
                r
                for r in rows
                if (r["candidate"], r["level"], r["preload_n"], r["load"])
                == (design, level, p, load)
            ]
            stress = np.array([r[f"p{n}_mpa"] for r in cases])
            weights = np.array([1000, 100, 10, 1])
            moment = weights @ stress**n
            yield {
                "candidate": design,
                "level": level,
                "preload_n": p,
                "load": load,
                "exponent": n,
                "equivalent_range_mpa": (moment / weights.sum()) ** (1 / n),
                "last_cycle_percent": 100 * stress[-1] ** n / moment,
            }


def pcb_stack():
    (layout,) = (REPO_ROOT / "src/pcb/battery_pcb").glob("*.kicad_pcb")
    text = layout.read_text()
    overall = float(re.search(r"\(general\s+\(thickness ([.0-9]+)\)", text)[1])
    stack = text.split("\t\t(stackup\n")[1].split("\n\t\t)")[0]
    thickness = list(map(float, re.findall(r"\(thickness ([.0-9]+)\)", stack)))
    require(
        len(thickness) == 9 and np.isclose(sum(thickness), overall), "stack-up mismatch"
    )
    step = load(DATA.parent / "battery-edge/substrate.json")["exchange"]["model_z_mm"]
    require(np.isclose(step, sum(thickness[2:-2])), "STEP thickness diverged")
    for reduction in (0, 0.01, 0.02, 0.05, 0.1):
        for mask in (False, True):
            t = overall * (1 - reduction) - (
                0 if mask else thickness[0] + thickness[-1]
            )
            yield {
                "nominal_mm": overall,
                "step_mm": step,
                "reduction_fraction": reduction,
                "include_mask": int(mask),
                "assumed_mm": round(t, 5),
                "drawing_min_mm": 1.58,
                "delta_mm": round(t - 1.58, 5),
                "status": "HOLD",
            }


def check_ribs():
    rows = read(DATA / "ribs.csv")
    require(
        list(recipes())[7] == load(PROFILES / "battery-rib-7.json"),
        "changed selected rib",
    )
    for r, key in zip(rows, RIB_CASES, strict=True):
        require(
            (r["level"], int(r["candidate"])) == key
            and float(r["residual_n"]) < 1e-6
            and all(
                np.isfinite(float(v)) and float(v) > 0
                for k, v in r.items()
                if k not in ("candidate", "level", "residual_n")
            ),
            "invalid candidate data",
        )
    for match, level in zip(
        read(DATA / "mesh.csv"), ("coarse", "medium", "fine"), strict=True
    ):
        (candidate,) = [
            row for row in rows if row["candidate"] == "7" and row["level"] == level
        ]
        require(
            match["level"] == level
            and match["elements"] == candidate["elements"]
            and 0 <= float(match["max_distance_mm"]) < 1e-8,
            "candidate mesh mismatch",
        )
    # Keep at least the previous local gap and allow 0.05 g above the previous rib.
    ref = rows[0]
    eligible = [
        r
        for r in rows[:13]
        if float(r["pcb_gap_mm"]) >= float(ref["pcb_gap_mm"]) - 1e-6
        and float(r["added_g"]) <= float(ref["added_g"]) + 0.05
    ]
    for metric in (
        "rim_floor_mm_n",
        "rim_tab_mm_n",
        "wall_floor_mm_n",
        "wall_tab_mm_n",
    ):
        require(
            min(eligible, key=lambda r: float(r[metric]))["candidate"] == "7",
            "review rib selection",
        )
    require(
        load(DATA / "bridge.json")["profile"] == load(PROFILE), "changed GNSS recipe"
    )
    require(
        load(DATA / "seven-comparison.json")["rib"] == list(recipes())[7]
        and load(DATA / "seven-comparison.json")["battery_bay"]
        == load(PROFILES / "battery-stiffness.json"),
        "bay scan settings changed",
    )
    require(
        load(DATA / "bridge-comparison.json")["bridge"]
        == load(DATA / "bridge.json")["model"],
        "bridge scan and model disagree",
    )
    for label, overlaps in (("seven", 1), ("bridge", 3)):
        report = load(DATA / (label + "-summary.json"))
        comparison = load(DATA / (label + "-comparison.json"))
        measured = defaultdict(float)
        for hit in read(DATA / (label + "-regions.csv")):
            measured[hit["left"] + " / " + hit["right"]] += float(hit["volume_mm3"])
        expected = {
            r["pair"]: r["after_mm3"] for r in comparison["pairs"] if r["after_mm3"] > 0
        }
        require(
            len(expected) == overlaps
            and expected.keys() == measured.keys()
            and all(abs(expected[k] - v) < 1e-5 for k, v in measured.items()),
            "incomplete overlap records",
        )
        require(
            report["instances"] == 81
            and report["instance_pairs"] == 3240
            and report["incomplete"] == 0
            and report["overlaps"] == overlaps
            and not comparison["new"]
            and comparison["status"] == "HOLD",
            "review assembly findings",
        )
    return rows


def firmware():
    results = load(DATA / "order.json")
    original = load(DATA.parent / "offline/trials.json")
    require(
        results["host_sha256"] == original["host_sha256"]
        and results["status"] == "HOLD",
        "SITL binary changed",
    )
    count = 0
    for (i, visible), r in zip(
        product(range(8), (False, True)), results["reversed_order"], strict=True
    ):
        case = original["cases"][i]
        require(
            (r["case"], r["default_visibility"]) == (i, visible)
            and r["requested"] == r["matched"] == case["matched"]
            and not (
                r["different"]
                or r["missing"]
                or r["hidden"]
                or r["extra"]
                or r["changed_type_or_value"]
            ),
            "readback discrepancy",
        )
        count += r["matched"]
    package = load(REFERENCE)
    startup = load(DATA / "startup.json")
    raw = decode(package, "image", package["image_maxsize"])

    require(
        startup["image_sha256"] == sha256(raw).hexdigest()
        and startup["status"] == "HOLD"
        and (int(startup["start"], 16), int(startup["end"], 16))
        == (START, START + COUNT * 4)
        and [int(r["pointer"], 16) for r in startup["entries"]]
        == list(constructors(raw))
        and all(r["function"] for r in startup["entries"]),
        "constructor mismatch",
    )
    for i, (overlays, values) in enumerate(scenarios()):
        require(
            overlays == original["cases"][i]["overlays"]
            and len(values) == original["cases"][i]["matched"],
            "defaults changed",
        )
    return count


def electronics():
    check_table(DATA / "heat.csv", heat_cases())
    pulse = read(DATA / "pulse.csv")
    for ((ref, s), ret, limit, opened), row in zip(
        product(zip(RATINGS, routes()), (0.5, 1.0), (1.1, 1.5), (0, 1)),
        pulse,
        strict=True,
    ):
        trace, p = transient(ref, s, ret, limit, opened)
        require(
            (
                row["ref"],
                float(row["retention"]),
                float(row["limit_scale"]),
                int(row["disconnect"]),
            )
            == (ref, ret, limit, opened)
            and 0 <= float(row["max_difference_v"]) < 0.002
            and np.allclose(
                [float(row[k]) for k in ("i2t_a2s", "sampled_low_v", "end_load_v")],
                [p["i2t"], min(trace[:118, 1]), trace[-1, 2]],
                rtol=1e-6,
                atol=1e-9,
            ),
            "transient changed",
        )
    layout = read(DATA / "layout.csv")
    landing = load(DATA / "landing.json")
    prior = load(DATA.parent / "clearance-study/candidate.json")
    require(
        len(layout) == 29
        and layout[0]["findings"] == "0"
        and landing["source"] == prior["layout_sha256"]
        and landing["drills"] == prior["drills"]
        and len(landing["trials"]) == 5
        and landing["status"] == "HOLD"
        and [(r["x_mm"], r["y_mm"]) for r in landing["trials"]]
        == [(0, 0), *product((-0.1, 0.1), repeat=2)]
        and not landing["trials"][0]["violations"]
        and "unconnected_items 3" in layout[27]["types"]
        and all("clearance" in r["violations"] for r in landing["trials"][1:])
        and not any(r["unconnected"] for r in landing["trials"]),
        "J53 checks changed",
    )


def derived():
    joints = list(mechanical())
    return {
        "joints": joints,
        "cycles": list(cycle_screen(joints)),
        "wiring": list(trials()),
        "stack": list(pcb_stack()),
    }


def verify():
    rows = derived()
    for name, expected in rows.items():
        check_table(DATA / (name + ".csv"), expected)
    require(bounds(load(DEFAULT)) == load(DATA / "mass.json"), "mass intervals changed")
    electronics()
    return {
        "status": "HOLD",
        "rib_cases": len(check_ribs()),
        "joint_cases": len(rows["joints"]),
        "readbacks": firmware(),
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--collect",
        type=Path,
        help="read rib case directories and write derived tables",
    )
    opt = cli.parse_args()
    if opt.collect:
        write_csv(
            DATA / "ribs.csv",
            [
                load(opt.collect / level / str(i) / "result.json")
                for level, i in RIB_CASES
            ],
        )
        for name, rows in derived().items():
            write_csv(DATA / (name + ".csv"), rows)
    print(verify())
