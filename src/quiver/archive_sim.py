"""Offline defaults and readback regression for all eight parameter archive combinations."""

import argparse
import importlib.util
import json
import socket
from hashlib import sha256
from math import isclose, isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

from quiver.group_inventory import records
from quiver.parameter_review import BASE, overlay_report
from quiver.sitl_review import RECORDS, run_host


def scenarios():
    data = records()
    for entry in overlay_report(data):
        if entry["conflicts"]:
            raise ValueError("ambiguous parameter fragments")
        selections = data[BASE].copy()
        for overlay in entry["overlays"]:
            selections.update(data[overlay])
        yield entry["overlays"], {k: float(v) for k, v in selections.items()}


def compare(expected, result):
    if (
        result["armed"] is not False
        or result["standby_confirmed"] is not True
        or not all(isfinite(x) for x in result["received"].values())
    ):
        raise ValueError("invalid standby record")
    seen = result["received"]
    changes = {
        k: {"archived": v, "observed": seen[k]}
        for k, v in expected.items()
        if k in seen and not isclose(v, seen[k], rel_tol=1e-6, abs_tol=1e-9)
    }
    missing = sorted(expected.keys() - seen.keys())
    return {
        "requested": len(expected),
        "matched": len(expected) - len(missing) - len(changes),
        "missing": missing,
        "different": changes,
    }


def run(binary, dialect_path, output):
    if sorted(name for _, name in socket.if_nameindex()) != ["lo"]:
        raise ValueError(
            "run inside an isolated Linux network namespace with only loopback"
        )
    spec = importlib.util.spec_from_file_location("sitl_dialect", dialect_path)
    dialect = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dialect)
    output.mkdir(parents=True)
    results = []
    for i, (overlays, values) in enumerate(scenarios()):
        with TemporaryDirectory(dir=output) as work:
            try:
                host = run_host(
                    binary,
                    dialect,
                    values,
                    Path(work) / "trial",
                    150 + i,
                    inventory=True,
                )
            finally:
                (output / f"case-{i}.log").write_bytes(
                    (Path(work) / "trial/host.log").read_bytes()
                )
            result = compare(values, host)
            print(i, overlays, result, flush=True)
            results.append(dict(overlays=overlays, **result, host=host))
    data = {
        "revision": json.loads((RECORDS / "firmware.json").read_text())[
            "reported_revision"
        ],
        "host_sha256": sha256(binary.read_bytes()).hexdigest(),
        "cases": results,
        "scope": "Fresh disarmed SITL startup defaults with only loopback available. No writes or arm commands.",
    }
    (output / "trials.json").write_text(
        json.dumps(data, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("dialect", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.binary.resolve(), args.dialect.resolve(), args.output)
