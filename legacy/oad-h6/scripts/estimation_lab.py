"""Compare dead reckoning and position fusion on a simulated one-axis cart."""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

import numpy as np

from oad.estimation import AxisFilter


def experiment(seed: int = 42, *, outage: bool = True, bias: float = 0.0) -> dict[str, np.ndarray]:
    """Use identical noise draws for paired experiments with and without fixes."""
    rng = np.random.default_rng(seed)
    dt = 0.05
    steps = np.arange(601)
    time = steps * dt
    # Ground truth comes from a smooth analytic trajectory, independent of the filter.
    omega = 2 * np.pi / 12
    truth = 4 * (1 - np.cos(omega * time))
    velocity = 4 * omega * np.sin(omega * time)
    accel_std, position_std = 0.25, 0.5
    acceleration = np.diff(velocity) / dt + rng.normal(bias, accel_std, len(steps) - 1)
    fixes = truth + rng.normal(0, position_std, len(steps))
    fixes[(steps == 0) | (steps % 10 != 0)] = np.nan
    if outage:
        fixes[(time >= 10) & (time < 18)] = np.nan

    estimator = AxisFilter(accel_std=accel_std, position_std=position_std)
    estimate = np.zeros_like(time)
    sigma = np.zeros_like(time)
    dead = np.zeros_like(time)
    speed = 0.0
    for i, a in enumerate(acceleration, start=1):
        dead[i] = dead[i - 1] + speed * dt + 0.5 * a * dt ** 2
        speed += a * dt
        estimator.predict(a, dt)
        if np.isfinite(fixes[i]):
            estimator.observe(fixes[i])
        estimate[i] = estimator.state[0]
        sigma[i] = np.sqrt(estimator.covariance[0, 0])

    return dict(time_s=time, truth_m=truth, fix_m=fixes, dead_m=dead, fused_m=estimate,
                sigma_m=sigma, acceleration_mps2=np.r_[np.nan, acceleration])


def save(data: dict[str, np.ndarray], directory: Path) -> None:
    from matplotlib.figure import Figure

    directory.mkdir(exist_ok=True, parents=True)
    with (directory / "cart.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(data)
        for row in zip(*data.values()):
            writer.writerow(["" if np.isnan(v) else v for v in row])

    fig = Figure(figsize=(10, 5.5), layout="constrained")
    top, bottom = fig.subplots(2, 1, sharex=True, height_ratios=(2, 1))
    t = data["time_s"]
    top.plot(t, data["truth_m"], color="#152b44", label="True position")
    top.plot(t, data["fix_m"], ".", color="#b65419", label="Position fix")
    top.plot(t, data["dead_m"], "--", color="#8064a2", label="Dead reckoning")
    top.plot(t, data["fused_m"], color="#00796b", label="Fused estimate")
    top.set_ylabel("Position (m)")
    top.legend(loc="lower center", bbox_to_anchor=(0.5, 1), ncol=4, frameon=False)
    bound = 2 * data["sigma_m"]
    bottom.fill_between(t, -bound, bound, color="#c6e8e4", label="Model ±2σ")
    bottom.plot(t, data["fused_m"] - data["truth_m"], color="#00695c", label="Estimate − truth")
    bottom.set(xlabel="Time (s)", ylabel="Error (m)")
    bottom.legend(loc="upper left", frameon=False, ncol=2)
    for axes in (top, bottom):
        axes.grid(alpha=0.2)
        axes.spines[["top", "right"]].set_visible(False)
        axes.margins(x=0)
    fig.savefig(directory / "cart.png", dpi=150)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("build/estimation"))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--no-outage", action="store_true", help="keep every scheduled fix")
    parser.add_argument("--bias", type=float, default=0.0, help="accelerometer offset in m/s²")
    args = parser.parse_args()
    if args.seed < 0 or not np.isfinite(args.bias):
        parser.error("use a nonnegative seed and a finite bias")
    data = experiment(args.seed, outage=not args.no_outage, bias=args.bias)
    save(data, args.out)
    print(f"Synthetic cart, {np.isfinite(data['fix_m']).sum()} position fixes")
    for key in ("dead_m", "fused_m"):
        error = data[key] - data["truth_m"]
        print(f"{key} RMSE = {np.sqrt(np.mean(error ** 2)):.3f} m")
    print(f"Saved cart.csv and cart.png in {args.out}")


if __name__ == "__main__":
    main()
