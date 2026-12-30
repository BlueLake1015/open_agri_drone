"""Convert five resistance readings in physical station order to positions."""
from __future__ import annotations

import argparse
import math
from collections.abc import Sequence


def residuals(ohms: Sequence[float], span_mm: float = 80.0) -> list[float]:
    """Two-point calibration, using the three interior taps as held-out checks."""
    if len(ohms) != 5 or not all(math.isfinite(r) and r >= 0 for r in ohms):
        raise ValueError("enter five finite, nonnegative readings in ohms")
    if any(b <= a for a, b in zip(ohms, ohms[1:])):
        raise ValueError("readings must increase from the clipped end")
    if not math.isfinite(span_mm) or span_mm <= 0:
        raise ValueError("span must be positive and finite")
    return [span_mm * ((r - ohms[0]) / (ohms[-1] - ohms[0]) - i / 4)
            for i, r in enumerate(ohms)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ohms", nargs=5, type=float, help="ohms from the common terminal")
    parser.add_argument("--span-mm", type=float, default=80.0)
    args = parser.parse_args()
    try:
        errors = residuals(args.ohms, args.span_mm)
    except ValueError as exc:
        parser.error(str(exc))
    for station, error in enumerate(errors):
        print(f"Station {station}   error {error:+.3f} mm")
