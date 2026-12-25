"""Loopback-only disarmed regression with both simulated GPS sources off and dropped replies."""

import argparse
import importlib.util
import json
import socket
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from quiver.archive_sim import compare, scenarios
from quiver.sitl_review import RECORDS, run_host


def exercise(root, output):
    if sorted(x for _, x in socket.if_nameindex()) != ["lo"]:
        raise ValueError("use an isolated loopback namespace")
    binary = root / "source/build/sitl/bin/arducopter"
    baseline = json.loads((RECORDS / "offline/trials.json").read_text())
    if sha256(binary.read_bytes()).hexdigest() != baseline["host_sha256"]:
        raise ValueError("unrecognized host build")
    spec = importlib.util.spec_from_file_location("sitl_dialect", root / "dialect.py")
    dialect = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dialect)
    rows = []
    for i, (overlays, values) in enumerate(scenarios()):
        for model in ("x", "quad"):
            expected = values | {"SIM_GPS1_ENABLE": 0.0, "SIM_GPS2_ENABLE": 0.0}
            with TemporaryDirectory() as work:
                host = run_host(
                    binary,
                    dialect,
                    expected,
                    Path(work) / "case",
                    210 + 2 * i + int(model == "x"),
                    inventory=True,
                    model=model,
                    loss_trial=True,
                )
            result = compare(expected, host)
            row = dict(
                case=i,
                overlays=overlays,
                model=model,
                armed=host["armed"],
                standby=host["standby_confirmed"],
                dropped=len(host["dropped"]),
                **result,
            )
            print(row, flush=True)
            if result["matched"] != len(expected) or not set(expected) <= set(
                host["dropped"]
            ):
                raise ValueError("incomplete recovery")
            rows.append(row)
    with output.open("x") as stream:
        json.dump(
            {"host_sha256": baseline["host_sha256"], "status": "HOLD", "cases": rows},
            stream,
            indent=2,
        )
        stream.write("\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    exercise(args.root.resolve(), args.output)
