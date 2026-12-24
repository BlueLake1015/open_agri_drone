"""Current-limited output fixture, track losses and enclosure thermal response."""

import argparse
import subprocess
from itertools import product
from pathlib import Path

import numpy as np
from scipy.integrate import solve_ivp
from scipy.linalg import expm

from quiver.active_rails import PARTS
from quiver.board_fit import write_csv
from quiver.bom import REPO_ROOT
from quiver.network_review import read

DATA = REPO_ROOT / "verification/digital"
# The third output uses a synthetic 1 A scale and efficiency.
RATINGS = {p[0]: p[4:7] for p in PARTS} | {"U4": (5.0, 1.0, 0.85)}


def routes():
    rows = read(DATA / "routes.csv")
    if len(rows) != 6 or [r["ref"] for r in rows] != list(RATINGS) * 2:
        raise ValueError("unexpected route set")
    return [float(r["squares"]) for r in rows[3:]]


def copper(squares, um, rise):
    if (
        not np.all(np.isfinite([squares, um, rise]))
        or min(squares, um) <= 0
        or rise < 0
    ):
        raise ValueError("invalid copper case")
    return 0.01724 * squares / um * (1 + 0.00393 * rise)


def thermal(fraction, um, sink, squares):
    # Three converter cases, PCB, enclosure. All temperatures relative to ambient.
    g = np.zeros((5, 5))
    for i, j, r in (
        (0, 3, 6),
        (1, 3, 5),
        (2, 3, 9),
        (0, 4, 12),
        (1, 4, 12),
        (2, 4, 16),
        (3, 4, 4),
    ):
        v = np.eye(5)[i] - np.eye(5)[j]
        g += np.outer(v, v) / r
    g[4, 4] += 1 / sink
    cap = np.array([20, 25, 10, 140, 450])
    currents = np.array([imax * fraction for _, imax, _ in RATINGS.values()])
    loss = [
        v * current * (1 / eff - 1)
        for current, (v, _, eff) in zip(currents, RATINGS.values())
    ]
    trace = currents**2 * np.array([copper(s, um, 0) for s in squares])
    # Include temperature-dependent copper losses as linear positive feedback.
    g[3, 3] -= 0.00393 * sum(trace)
    np.linalg.cholesky(g)
    q = np.array([*loss, sum(trace + 0.01 * currents**2), 0])
    steady = np.linalg.solve(g, q)
    hot = trace * (1 + 0.00393 * steady[3])
    if not np.isclose(steady[4] / sink, sum(q) - sum(trace) + sum(hot), rtol=1e-10):
        raise ValueError("heat balance failed")
    warm = steady - expm(-600 * g / cap[:, None]) @ steady
    if not np.all((0 < warm) & (warm <= steady)):
        raise ValueError("invalid thermal step")
    for j, key in enumerate(RATINGS):
        yield {
            "ref": key,
            "load_fraction": fraction,
            "copper_um": um,
            "sink_k_w": sink,
            "track_mw": hot[j] * 1e3,
            "track_mv": hot[j] / currents[j] * 1e3,
            "case_600s_k": warm[j],
            "case_steady_k": steady[j],
            "board_k": steady[3],
            "box_k": steady[4],
        }


def heat_cases():
    squares = routes()
    return [
        row
        for args in product((0.25, 0.5, 1.0), (18, 35, 70), (1, 3, 6))
        for row in thermal(*args, squares)
    ]


def transient(ref, squares, retention, limit, opened):
    """Piecewise constant shunt conductance and an upstream capacitor."""
    v, i, _ = RATINGS[ref]
    slope = 0.03 * v / i
    path = copper(squares, 35, 0) + 0.01
    c = 470e-6 * retention
    max_a = limit * i
    low = 0.2 * i / v
    high = 2 * i / v

    def equivalent(g):
        return g / (1 + g * path)

    initial = v / (1 + slope * equivalent(low))
    segments = [
        (0.0001, 0.0003, high),
        (0.0003, 0.0006, 0 if opened else high),
        (0.0006, 0.001, 0 if opened else low),
    ]
    state = [initial, 0.0]
    trace = []
    for start, stop, g in segments:
        y = equivalent(g)

        def rhs(_, u, y=y):
            current = u[0] * y
            return [(min(max_a, (v - u[0]) / slope) - current) / c, current**2]

        t = np.linspace(start, stop, 61)
        sol = solve_ivp(rhs, (start, stop), state, t_eval=t, rtol=1e-10, atol=1e-13)
        if not sol.success:
            raise ValueError("transient failed")
        state = sol.y[:, -1]
        trace.extend(
            zip(
                t[1:-1],
                sol.y[0, 1:-1],
                sol.y[0, 1:-1] / (1 + g * path) if g else np.zeros(len(t) - 2),
            )
        )
    return np.array(trace), {
        "v": v,
        "slope": slope,
        "cap": c,
        "max_a": max_a,
        "path": path,
        "low": low,
        "high": high,
        "initial": initial,
        "i2t": state[1],
    }


def simulate(simulator, out):
    out.mkdir(parents=True)
    write_csv(out / "heat.csv", heat_cases())
    deck = [
        "* Three isolated behavioral output paths. Forced disconnect, no fuse trip law.",
        "Vstep step 0 pulse(0 1 100u 1n 1n 500u 2m)",
        "Vopen opened 0 pulse(0 1 300u 1n 1n 2m 4m)",
    ]
    records = []
    signals = []
    for idx, ((ref, s), retention, limit, opened) in enumerate(
        product(zip(RATINGS, routes()), (0.5, 1.0), (1.1, 1.5), (False, True))
    ):
        trace, p = transient(ref, s, retention, limit, opened)
        a, b = f"a{idx}", f"b{idx}"
        # The path is disconnected by increasing its resistance at a prescribed instant.
        deck.extend(
            [
                f"Bsrc{idx} 0 {a} I=min({p['max_a']},({p['v']}-v({a}))/{p['slope']})",
                f"C{idx} {a} 0 {p['cap']}",
                f"Bpath{idx} {a} {b} I=(v({a})-v({b}))/({p['path']}+{int(opened)}*1e8*v(opened))",
                f"Bload{idx} {b} 0 I=v({b})*({p['low']}+{p['high'] - p['low']}*v(step))",
            ]
        )
        signals.extend([f"v({a})", f"v({b})"])
        records.append(
            (
                {
                    "ref": ref,
                    "retention": retention,
                    "limit_scale": limit,
                    "disconnect": int(opened),
                    "i2t_a2s": p["i2t"],
                    "sampled_low_v": min(trace[:118, 1]),
                    "end_load_v": trace[-1, 2],
                },
                trace,
            )
        )
    deck += [
        ".options reltol=1e-7 abstol=1e-10",
        ".control",
        "set wr_singlescale",
        "set numdgt=14",
        "tran 0.1u 1m",
        "wrdata samples.txt " + " ".join(signals),
        "quit",
        ".endc",
        ".end",
    ]
    (out / "outputs.cir").write_text("\n".join(deck) + "\n")
    with (out / "simulator.log").open("w") as stream:
        subprocess.run(
            [simulator, "-n", "-b", "outputs.cir"],
            cwd=out,
            stdout=stream,
            stderr=subprocess.STDOUT,
            check=True,
        )
    values = np.loadtxt(out / "samples.txt")
    if (
        values.shape[1] != len(signals) + 1
        or values[-1, 0] < 0.001 - 1e-12
        or not np.all(np.diff(values[:, 0]) > 0)
    ):
        raise ValueError("incomplete transient")
    for j, (row, trace) in enumerate(records):
        delta = max(
            np.max(
                abs(
                    np.interp(trace[:, 0], values[:, 0], values[:, 2 * j + k])
                    - trace[:, k]
                )
            )
            for k in (1, 2)
        )
        if not delta < 0.002:
            raise ValueError(f"{row} SPICE discrepancy {delta}")
        row["max_difference_v"] = delta
    write_csv(out / "pulse.csv", [r for r, _ in records])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--ngspice", type=Path, required=True)
    args = cli.parse_args()
    simulate(args.ngspice.resolve(), args.output)
