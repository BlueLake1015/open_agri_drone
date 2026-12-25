"""Cross-check capacitor charging and shared copper with an ideal current-limited source."""

import argparse
import subprocess
from itertools import product
from pathlib import Path

import numpy as np

from quiver.board_fit import write_csv
from quiver.bom import REPO_ROOT
from quiver.network_review import read
from quiver.rail_transient import RATINGS, copper

DATA = REPO_ROOT / "verification/combined"


def cases():
    for path in read(DATA / "paths.csv"):
        key = path["ref"]
        v, i, _ = RATINGS[key]
        for thickness, cap, esr, scale in product(
            (18, 35), (235, 470), (0.01, 0.08), (1.1, 1.5)
        ):
            sq = float(path["common_sq"]) + float(path["cap_sq"])
            trace = copper(sq, thickness, 0)
            limit = i * scale
            r = 0.03 * v / i + trace + esr
            c = cap * 1e-6
            knee = v - limit * r
            if knee <= 0:
                raise ValueError("fixture does not enter current limiting")
            t = c * knee / limit
            tau = c * r
            t95 = (
                t + tau * np.log((v - knee) / (0.05 * v))
                if knee < 0.95 * v
                else c * 0.95 * v / limit
            )
            integral = limit**2 * (t + tau / 2)
            if not np.isclose(
                0.5 * c * v * v,
                (v * limit * t - limit**2 * t * t / (2 * c))
                + 0.5 * c * (v - knee) ** 2,
            ):
                raise ValueError("charge energy mismatch")
            yield {
                "ref": key,
                "copper_um": thickness,
                "cap_uf": cap,
                "esr_ohm": esr,
                "limit_scale": scale,
                "limit_a": limit,
                "series_ohm": r,
                "knee_s": t,
                "tau_s": tau,
                "t95_s": t95,
                "i2t_a2s": integral,
                "track_mj": trace * integral * 1000,
            }


def voltage(row, time):
    v = RATINGS[row["ref"]][0]
    dt = time - row["knee_s"]
    return np.where(
        dt <= 0,
        time * row["limit_a"] * 1e6 / row["cap_uf"],
        v
        - row["series_ohm"]
        * row["limit_a"]
        * np.exp(-np.maximum(dt, 0) / row["tau_s"]),
    )


def simulate(exe, out):
    out.mkdir(parents=True)
    records = list(cases())
    deck = ["* No-load output charge. Equivalent series trace, ESR and source droop."]
    signals = []
    for j, row in enumerate(records):
        v = RATINGS[row["ref"]][0]
        deck.extend(
            [
                f"B{j} 0 q{j} I=min({row['limit_a']},({v}-v(q{j}))/{row['series_ohm']})",
                f"C{j} q{j} 0 {row['cap_uf']}u ic=0",
            ]
        )
        signals.append(f"v(q{j})")
    deck += [
        ".options reltol=1e-8 abstol=1e-11",
        ".control",
        "set wr_singlescale",
        "set numdgt=14",
        "tran 0.1u 4m uic",
        "wrdata samples.txt " + " ".join(signals),
        "quit",
        ".endc",
        ".end",
    ]
    (out / "charge.cir").write_text("\n".join(deck) + "\n")
    with (out / "charge.log").open("w") as stream:
        subprocess.run(
            [exe.resolve(), "-n", "-b", "charge.cir"],
            cwd=out,
            stdout=stream,
            stderr=subprocess.STDOUT,
            check=True,
        )
    samples = np.loadtxt(out / "samples.txt").T
    t = samples[0]
    if t[-1] < 0.003999 or not np.all(np.diff(t) > 0):
        raise ValueError("incomplete transient")
    for row, values in zip(records, samples[1:], strict=True):
        row["peak_error_v"] = np.max(abs(voltage(row, t) - values))
        if not row["peak_error_v"] < 1e-4:
            raise ValueError(row)
    write_csv(out / "charge.csv", records)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("ngspice", type=Path)
    cli.add_argument("output", type=Path)
    opt = cli.parse_args()
    simulate(opt.ngspice, opt.output)
