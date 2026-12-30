"""Check timing and vertical-axis conventions in a saved OAD CSV, offline."""
from __future__ import annotations

import argparse
import csv
import math
from pathlib import Path


def summarize(path: Path) -> dict[str, float | int]:
    """Compare change in relative altitude with integrated down velocity.

    Both quantities come from GLOBAL_POSITION_INT. Agreement checks internal
    consistency only. A gap can invalidate the trapezoidal approximation.
    """
    with path.open(newline="", encoding="utf-8-sig") as stream:
        rows = csv.DictReader(stream)
        if not {"t", "alt", "vz"}.issubset(rows.fieldnames or ()):
            raise ValueError("CSV needs t, alt and vz columns")
        samples = []
        for row in rows:
            try:
                sample = tuple(float(row[k]) for k in ("t", "alt", "vz"))
            except (TypeError, ValueError) as exc:
                raise ValueError(f"line {rows.line_num} needs numeric t, alt and vz") from exc
            if not all(map(math.isfinite, sample)):
                raise ValueError(f"nonfinite measurement at line {rows.line_num}")
            if samples and sample[0] <= samples[-1][0]:
                raise ValueError(f"time must increase at line {rows.line_num}")
            samples.append(sample)
    if len(samples) < 2:
        raise ValueError("need at least two samples")
    intervals = [b[0] - a[0] for a, b in zip(samples, samples[1:])]
    rise = -math.fsum(dt * (a[2] + b[2]) / 2 for dt, a, b in
                      zip(intervals, samples, samples[1:]))
    change = samples[-1][1] - samples[0][1]
    return dict(samples=len(samples), duration_s=samples[-1][0] - samples[0][0],
                min_interval_s=min(intervals), max_interval_s=max(intervals),
                altitude_change_m=change, integrated_rise_m=rise, residual_m=change - rise)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_file", type=Path)
    args = parser.parse_args()
    try:
        summary = summarize(args.csv_file)
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))
    for label, value in summary.items():
        print(f"{label} = {value:.8g}")
