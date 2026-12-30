"""Condense the J8 sheet network to six ports and vary the five column contact resistances."""

import argparse
import json
from pathlib import Path

import numpy as np

from quiver.bay_nonlinear import factor
from quiver.board_fit import write_csv
from quiver.routing_sheet import network, raster


def reduce_ports(matrix, ports):
    fixed = np.concatenate(ports)
    if len(set(fixed)) != len(fixed) or not all(len(p) > 0 for p in ports):
        raise ValueError("ambiguous ports")
    free = np.ones(matrix.shape[0], bool)
    free[fixed] = False
    selector = np.repeat(np.eye(len(ports)), list(map(len, ports)), axis=0)
    k = matrix[free][:, free]
    src = matrix[free][:, fixed] @ selector
    solution = factor(k)(src)
    residual = float(abs(k @ solution - src).max())
    c = selector.T @ (matrix[fixed][:, fixed] @ selector) - src.T @ solution
    if (
        residual > 1e-8
        or not np.allclose(c, c.T, atol=1e-8)
        or abs(c.sum(axis=1)).max() > 1e-7
    ):
        raise ValueError("unbalanced port reduction")
    return (c + c.T) / 2, residual


def response(c, series):
    """Hold J8 at unit potential. All J9 terminals see the same external sink."""
    c = np.asarray(c)
    series = np.asarray(series)
    if (
        c.shape != (6, 6)
        or series.shape != (5,)
        or not np.isfinite(series).all()
        or min(series) < 0
        or not np.isfinite(c).all()
        or not np.allclose(c, c.T, atol=1e-8)
        or abs(c.sum(axis=1)).max() > 1e-7
        or np.linalg.eigvalsh(c[1:, 1:]).min() <= 0
    ):
        raise ValueError("invalid contact or sheet matrix")
    currents = np.linalg.solve(np.eye(5) + c[1:, 1:] * series, -c[1:, 0])
    voltage = np.r_[1, series * currents]
    total = currents.sum()
    if (
        min(currents) < -1e-8
        or total <= 0
        or abs(total - voltage @ c @ voltage - series @ currents**2) > 1e-7
    ):
        raise ValueError("power balance failed")
    return 1 / total, currents / total


def cases(items):
    for item in items:
        c = item["matrix"]
        for ratio in (0, 0.01, 0.1, 1, 10):
            for site in range(6 if ratio else 1):
                series = np.full(5, float(ratio))
                if site:
                    series[site - 1] *= 2
                r, shares = response(c, series)
                yield dict(
                    variant=item["variant"],
                    terminals=item["terminals"],
                    pitch_mm=item["pitch_mm"],
                    series_squares=ratio,
                    doubled=site,
                    total_squares=round(r, 9),
                    **{f"P{k + 1}_fraction": round(v, 9) for k, v in enumerate(shares)},
                )


def run(folder, out, pitch):
    results = []
    for key in ("inset", "linked"):
        data = json.loads((folder / key / "power.json").read_text())
        holes = data["holes"]
        ids = raster(data, pitch)
        matrix = network(ids, [h["diameter"] for h in holes], 20)
        for mode, planes in (("all", range(4)), ("front", [0])):
            ports = [[] for _ in range(6)]
            for j, h in enumerate(holes):
                if h["terminal"] == "via":
                    continue
                idx = 0 if h["terminal"] == "J8" else int(h["pin"][1:])
                ports[idx].extend(k * len(holes) + j for k in planes)
            c, err = reduce_ports(matrix, ports)
            results.append(
                {
                    "variant": key,
                    "terminals": mode,
                    "pitch_mm": pitch,
                    "nodes": len(ids[ids >= 0]),
                    "dofs": matrix.shape[0],
                    "residual": err,
                    "matrix": c.tolist(),
                }
            )
            print(key, mode, err, flush=True)
        del matrix, ids
    out.mkdir(parents=True)
    (out / "ports.json").write_text(
        json.dumps(results, indent=2, allow_nan=False) + "\n"
    )
    write_csv(out / "contacts.csv", list(cases(results)))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--pitch", type=float, default=0.0625)
    args = cli.parse_args()
    run(args.folder, args.output, args.pitch)
