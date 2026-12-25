"""Check fresh and reused SITL storage on loopback. Only read parameters in standby."""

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
    host = sha256(binary.read_bytes()).hexdigest()
    if host != json.loads((RECORDS / "offline/trials.json").read_text())["host_sha256"]:
        raise ValueError("unrecognized host build")
    spec = importlib.util.spec_from_file_location("sitl_dialect", root / "dialect.py")
    dialect = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dialect)
    rows = []
    cases = list(scenarios())
    for i, (overlays, values) in enumerate(cases):
        with TemporaryDirectory() as work:
            prior = None
            initial = {}
            for phase, expected in [
                ("fresh", values),
                ("restart", values),
                ("base", cases[0][1]),
            ]:
                folder = Path(work) / phase
                result = run_host(
                    binary,
                    dialect,
                    expected,
                    folder,
                    231 + i,
                    inventory=True,
                    eeprom=prior,
                )
                image = folder / "eeprom.bin"
                row = dict(
                    case=i,
                    overlays=overlays,
                    phase=phase,
                    armed=result["armed"],
                    standby=result["standby_confirmed"],
                    storage_bytes=image.stat().st_size,
                    type_changes=sorted(
                        k for k in expected if result["types"].get(k) != initial.get(k)
                    )
                    if prior
                    else [],
                    **compare(expected, result),
                )
                if prior is None:
                    initial.update(result["types"])
                    prior = image
                if phase == "base":
                    row["removed_overlays"] = compare(
                        {k: v for k, v in values.items() if k not in expected}, result
                    )
                rows.append(row)
                print(row, flush=True)
    with output.open("x") as stream:
        json.dump(
            {"host_sha256": host, "status": "HOLD", "rows": rows},
            stream,
            indent=2,
            allow_nan=False,
        )
        stream.write("\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    exercise(args.root.resolve(), args.output)
