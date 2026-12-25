"""Measure the reviewed assembly and screen free wire probes. Never edit the original BOM."""

import argparse
import json
from pathlib import Path

from quiver.board_fit import write_csv
from quiver.cap_stack import measure
from quiver.exit_paths import installed
from quiver.plug_fit import pilot
from quiver.trial_distribution import extract, study


def run(reference, cad, sheets, out):
    out.mkdir(parents=True)
    parts = installed(reference, cad)
    (cap,) = [p for name, p in parts.items() if name.startswith("2412")]
    (sensor,) = [p for name, p in parts.items() if name.startswith("3210")]
    write_csv(out / "cap.csv", list(measure(cap, sensor)))
    records = extract(parts, sheets)
    data = {"status": "HOLD", "prints": records, "scenarios": list(study(records))}
    (out / "distribution.json").write_text(
        json.dumps(data, indent=2, allow_nan=False) + "\n"
    )
    return pilot(parts, out / "routing")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("reference", "cad", "sheets", "out"):
        cli.add_argument(key, type=Path)
    raise SystemExit(run(**vars(cli.parse_args())))
