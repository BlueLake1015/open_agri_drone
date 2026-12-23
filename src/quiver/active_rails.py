"""Cross-check two main-board converter output paths in a coupled DC fixture."""

import argparse
import subprocess
from itertools import product
from math import isclose
from pathlib import Path

import numpy as np

from quiver.board_fit import write_csv
from quiver.network_review import schematic

# Full-load nominal figures and the 10–100% single-output regulation envelope.
PARTS = (
    ("PS1", "REC20K-4805SZ", "F3", "+5V", 5.0, 4.0, 0.88, 0.0015),
    ("PS2", "REC30K-4812SZ", "F4", "+12V", 12.0, 2.5, 0.89, 0.01),
)


def check(board):
    parts, pins = schematic(board)
    for ref, model, fuse, rail, *_ in PARTS:
        if (
            parts[ref] != model
            or parts[fuse] != "0154005.DR"
            or pins[ref, "6"] != pins[fuse, "1"]
            or pins[fuse, "2"] != rail
            or [pins[ref, k] for k in ("1", "2", "4")] != ["HV+", "HV-", "GND"]
        ):
            raise ValueError(f"{ref} topology or device changed")


def path(spec, fraction, worst, series):
    _, _, _, _, vmax, imax, eff, typ = spec
    if not 0.1 <= fraction <= 1 or not 0 < series < 1:
        raise ValueError("outside fixture envelope")
    current = imax * fraction
    slope = vmax * (0.01 if worst else typ) / (0.9 * imax)
    intercept = vmax + 0.1 * imax * slope
    terminal = intercept - current * slope
    output = terminal - current * series
    loss = terminal * current * (1 / eff - 1)
    return {
        "intercept": intercept,
        "resistance": slope,
        "current": current,
        "output": output,
        "converter_loss": loss,
        "trace_loss": current**2 * series,
        "input_w": terminal * current / eff,
    }


def study(simulator, out):
    out.mkdir(parents=True)
    deck = [
        "* Main PCB PS1 and PS2 behavioral regulation and loss fixture",
        "Vin in 0 48",
    ]
    records = []
    signals = []
    for i, (a, b, corner, r) in enumerate(
        product((0.1, 0.5, 1.0), (0.1, 0.5, 1.0), (False, True), (0.01, 0.05, 0.1))
    ):
        branches = [
            path(spec, f, corner, r) for spec, f in zip(PARTS, (a, b), strict=True)
        ]
        # Synthetic thermal resistances of 10 and 15 K/W to ambient and 20 K/W between cases.
        rise = np.linalg.solve(
            [[0.15, -0.05], [-0.05, 1 / 15 + 0.05]],
            [p["converter_loss"] for p in branches],
        )
        if not isclose(
            rise[0] / 10 + rise[1] / 15, sum(p["converter_loss"] for p in branches)
        ):
            raise ValueError("unbalanced heat flow")
        for j, (spec, p) in enumerate(zip(PARTS, branches, strict=True)):
            n = f"{i}_{j}"
            v, eff = spec[4], spec[6]
            # An ideal sense source places positive current in the direction of load flow.
            deck += [
                f"Breg{n} src{n} 0 V={p['intercept']}-{p['resistance']}*I(Vsense{n})",
                f"Vsense{n} src{n} net{n} 0",
                f"Rpath{n} net{n} out{n} {r}",
                f"Iload{n} out{n} 0 {p['current']}",
                f"Bdraw{n} in 0 I=V(net{n})*I(Vsense{n})/({eff}*V(in))",
            ]
            signals.append(f"v(out{n})")
            records.append(
                {
                    "case": i,
                    "ref": spec[0],
                    "rail": spec[3],
                    "fraction": (a, b)[j],
                    "peer_fraction": (b, a)[j],
                    "slope_case": "max" if corner else "typical",
                    "path_ohm": r,
                    "load_a": p["current"],
                    "predicted_v": p["output"],
                    "input_w": p["input_w"],
                    "path_w": p["trace_loss"],
                    "converter_w": p["converter_loss"],
                    "illustrative_rise_k": rise[j],
                    "deviation_percent": 100 * (p["output"] / v - 1),
                }
            )
    deck += [
        ".control",
        "set wr_singlescale",
        "set numdgt=14",
        "op",
        "wrdata port.txt i(Vin) " + " ".join(signals),
        "quit",
        ".endc",
        ".end",
    ]
    (out / "rails.cir").write_text("\n".join(deck) + "\n")
    with (out / "solver.log").open("w") as log:
        subprocess.run(
            [simulator, "-n", "-b", "rails.cir"],
            cwd=out,
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
        )
    _, source, *outputs = map(float, (out / "port.txt").read_text().split())
    if not isclose(-48 * source, sum(r["input_w"] for r in records), rel_tol=1e-7):
        raise ValueError("fixture power mismatch")
    for row, voltage in zip(records, outputs, strict=True):
        if not isclose(voltage, row["predicted_v"], rel_tol=1e-7) or not isclose(
            row["input_w"],
            voltage * row["load_a"] + row["converter_w"] + row["path_w"],
            rel_tol=1e-7,
        ):
            raise ValueError("simulator result disagrees with DC energy balance")
        row["spice_v"] = voltage
    write_csv(out / "rails.csv", records)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("board", type=Path)
    cli.add_argument("--ngspice", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    check(args.board)
    study(args.ngspice.resolve(), args.output)
