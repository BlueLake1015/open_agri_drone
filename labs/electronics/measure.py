"""Evaluate unpowered resistance measurements in ohms with Python 3.10+."""
import argparse
import math
from dataclasses import dataclass


def _check(*values: float) -> None:
    if not all(math.isfinite(x) and x >= 0 for x in values):
        raise ValueError("use finite, nonnegative readings in ohms")


def sections(t0: float, t1: float, t2: float, t3: float, t4: float) -> list[float]:
    """Recover the four resistances by differencing consecutive readings from T0."""
    readings = [t0, t1, t2, t3, t4]
    _check(*readings)
    result = [b - a for a, b in zip(readings, readings[1:])]
    if any(r <= 0 for r in result):
        raise ValueError("taps must increase from T0 to T4, check for shorts or swapped readings")
    return result


@dataclass(frozen=True)
class Position:
    fraction: float
    excess_ohm: float


def position(ab: float, aw: float, wb: float, leads: float = 0.0) -> Position:
    """Infer electrical travel from A and the residual shared by both wiper readings."""
    _check(ab, aw, wb, leads)
    total = ab - leads
    if total <= 0 or min(aw, wb) < leads:
        raise ValueError("check the lead offset and the A-B resistance")
    fraction = 0.5 + 0.5 * ((aw - wb) / total)
    if not 0 <= fraction <= 1:
        raise ValueError("inconsistent readings, hold the wiper still for all three pairs")
    excess = ((aw - leads) + (wb - leads) - total) / 2
    return Position(fraction, excess)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="board", required=True)
    ladder = commands.add_parser("ladder", help="probe T0 to each tap, starting with T0 itself")
    ladder.add_argument("ohms", nargs=5, type=float, metavar="OHMS")
    knob = commands.add_parser("position", help="probe A-B, A-W, then W-B")
    for pair in ("ab", "aw", "wb"):
        knob.add_argument(pair, type=float)
    knob.add_argument("--leads", type=float, default=0.0, help="shorted probe resistance")
    args = parser.parse_args()
    try:
        if args.board == "ladder":
            for i, value in enumerate(sections(*args.ohms), 1):
                band = "inside" if 990 <= value <= 1010 else "outside"
                print(f"R{i}  {value:.2f} ohm  {band} nominal 1% band")
        else:
            result = position(args.ab, args.aw, args.wb, args.leads)
            print(f"Electrical position from A  {result.fraction:.2%}")
            print(f"Shared excess  {result.excess_ohm:+.2f} ohm")
            if result.excess_ohm < 0:
                print("Negative residual. Check meter uncertainty and repeat the measurements.")
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
