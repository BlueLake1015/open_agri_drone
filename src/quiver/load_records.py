"""Count stress cycles and reconcile measured mass groups without inferring missing values."""

import argparse
import itertools
import json
from collections import Counter
from math import isfinite
from pathlib import Path

import numpy as np

from quiver.board_fit import write_csv
from quiver.desk_mass import calculate, inventory
from quiver.distribution import combine
from quiver.fatigue import accumulate
from quiver.network_review import read
from quiver.stack_study import UNITS


def spectrum(rows):
    """Three-point rainflow count with the open residual counted as half cycles."""
    signal = []
    last = None
    for r in rows:
        t, v = float(r["seconds"]), float(r["stress_mpa"])
        if (
            not isfinite(v)
            or not isfinite(t)
            or (last is not None and t <= last)
            or not r["source"].strip()
            or not r["condition"].strip()
            or r["condition"] != rows[0]["condition"]
            or r["source"] != rows[0]["source"]
        ):
            raise ValueError(
                "use one trace with increasing time and a documented condition"
            )
        last = t
        if signal and signal[-1] == v:
            continue
        if len(signal) >= 2 and (v - signal[-1]) * (signal[-1] - signal[-2]) > 0:
            signal.pop()
        signal.append(v)
    cycles = Counter()
    stack = []
    for point in signal:
        stack.append(point)
        while len(stack) >= 3:
            delta = abs(stack[-3] - stack[-2])
            if abs(stack[-2] - stack[-1]) < delta:
                break
            if len(stack) == 3:
                cycles[delta] += 0.5
                stack.pop(0)
            else:
                cycles[delta] += 1
                del stack[-3:-1]
    for x, y in itertools.pairwise(stack):
        cycles[abs(x - y)] += 0.5
    if not cycles:
        raise ValueError("no nonzero cycles")
    return [
        {
            "condition": rows[0]["condition"],
            "range_mpa": x,
            "cycles": n,
            "source": rows[0]["source"],
        }
        for x, n in sorted(cycles.items())
    ]


def wire_term(first, last, linear_g_m):
    """Mass, centroid and local inertia of a straight uniform segment in g and mm."""
    a, b = np.asarray(first, dtype=float), np.asarray(last, dtype=float)
    if (
        a.shape != (3,)
        or b.shape != (3,)
        or not np.isfinite([*a, *b, linear_g_m]).all()
    ):
        raise ValueError("invalid wire data")
    delta = b - a
    length = np.linalg.norm(delta)
    mass = linear_g_m * length / 1000
    if mass <= 0 or not isfinite(mass):
        raise ValueError("positive segment and linear density required")
    return (
        mass,
        (a + b) / 2,
        mass * (np.eye(3) * np.dot(delta, delta) - np.outer(delta, delta)) / 12,
    )


def harnesses(rows):
    from quiver.bom import REPO_ROOT

    catalog = {r["id"]: r for r in read(REPO_ROOT / "verification/harness-stock.csv")}
    terms, seen = [], set()
    length = Counter()
    for r in rows:
        pair = r["id"], r["segment"]
        if (
            pair in seen
            or pair[0] not in catalog
            or not pair[1].strip()
            or not r["source"].strip()
            or not r["reviewer"].strip()
        ):
            raise ValueError("invalid, duplicate or unreviewed wire")
        seen.add(pair)
        a, b = [
            np.array([float(r[end + "_" + k + "_mm"]) for k in "xyz"])
            for end in ("start", "end")
        ]
        terms.append(wire_term(a, b, float(r["g_m"])))
        length[pair[0]] += np.linalg.norm(b - a)
    comparison = []
    for key, r in catalog.items():
        total = float(r["sum_mm"]) if r["sum_mm"] else None
        comparison.append(
            {
                "id": key,
                "guide_sum_mm": total,
                "modeled_mm": length.get(key),
                "delta_mm": length[key] - total if key in length and total else None,
                "review": r["review"],
            }
        )
    return terms, comparison


def nested(rows, units):
    # Gross populated board totals already include listed modules. Never add them twice.
    groups = {"3310": {"3251", "3312", "3313", "3330", "3332"}, "3320": {"3324"}}
    extras = {}
    reported = []
    allowed = {r["instance"] for r in units if r["instance"][:4] in groups}
    for r in rows:
        name = r["instance"]
        if (
            name not in allowed
            or name in extras
            or not r["source"].strip()
            or not r["reviewer"].strip()
        ):
            raise ValueError("unknown or unreviewed board total")
        total = float(r["gross_g"])
        keys = groups[name[:4]]
        if any(r[k] for k in set.union(*groups.values()) - keys):
            raise ValueError("component belongs to another group")
        values = [float(r[k]) for k in keys]
        if (
            not np.isfinite([total, *values]).all()
            or min(values) < 0
            or sum(values) >= total
        ):
            raise ValueError("invalid mass residual")
        extras[name] = total
        reported.append(
            {
                "instance": name,
                "gross_g": total,
                "components_g": sum(values),
                "remaining_g": total - sum(values),
            }
        )
    return extras, reported


def balance(board_rows, wire_rows, output):
    units = read(UNITS)
    extra, breakdown = nested(board_rows, units)
    terms, comparison = harnesses(wire_rows)
    base = calculate(list(inventory(units)), 0.2, 0.2, 748, 11400, extra)
    combined = combine(
        [
            (
                base["subtotal_g"],
                np.array(base["centroid_mm"]),
                np.array(base["tensor_kg_m2"]) * 1e9,
            ),
            *terms,
        ]
    )
    result = dict(
        status="HOLD",
        scope="Conditional partial inventory with whole-board geometry and separate wire segments",
        boards=breakdown,
        missing_cad=base["missing"],
        wire_segments=len(terms),
        **combined,
    )
    output.mkdir(parents=True)
    write_csv(output / "wires.csv", comparison)
    (output / "balance.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    opt = cli.parse_args()
    history = read(opt.folder / "stress.csv")
    if history:
        counts = spectrum(history)
        damage = accumulate(read(opt.folder / "curve.csv"), counts)
    balance(
        read(opt.folder / "boards.csv"), read(opt.folder / "segments.csv"), opt.output
    )
    if history:
        write_csv(opt.output / "counted.csv", counts)
        (opt.output / "fatigue.json").write_text(
            json.dumps(damage, indent=2, allow_nan=False) + "\n"
        )
