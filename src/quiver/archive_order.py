"""Check parameter order and group visibility on the pinned disarmed SITL host."""

import argparse
import importlib.util
import json
import socket
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from quiver.archive_sim import compare, scenarios
from quiver.sitl_review import RECORDS, run_host


def differences(ref, host, expected):
    result = compare(expected, host)
    fields = ref["received"].keys() & host["received"].keys()
    different = sorted(
        k
        for k in fields
        if ref["received"][k] != host["received"][k]
        or ref["types"][k] != host["types"][k]
    )
    return dict(
        **result,
        changed_type_or_value=different,
        hidden=sorted(ref["received"].keys() - host["received"].keys()),
        extra=sorted(host["received"].keys() - ref["received"].keys()),
    )


def replay(root, output):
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
    for i, ((overlays, values), case) in enumerate(
        zip(scenarios(), baseline["cases"], strict=True)
    ):
        if overlays != case["overlays"] or compare(values, case["host"])[
            "matched"
        ] != len(values):
            raise ValueError("archive baseline changed")
        for visible in (False, True):
            with TemporaryDirectory() as work:
                host = run_host(
                    binary,
                    dialect,
                    dict(reversed(values.items())),
                    Path(work) / "trial",
                    180 + 2 * i + visible,
                    inventory=True,
                    visible=visible,
                )
            diff = differences(case["host"], host, values)
            row = dict(case=i, default_visibility=visible, **diff)
            print(row, flush=True)
            rows.append(row)
    with output.open("x") as stream:
        json.dump(
            {
                "host_sha256": baseline["host_sha256"],
                "status": "HOLD",
                "reversed_order": rows,
            },
            stream,
            indent=2,
        )
        stream.write("\n")
    return any(
        r["changed_type_or_value"]
        or r["different"]
        or r["extra"]
        or (r["hidden"] and not r["default_visibility"])
        for r in rows
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("output", type=Path)
    opt = cli.parse_args()
    raise SystemExit(replay(opt.root.resolve(), opt.output))
