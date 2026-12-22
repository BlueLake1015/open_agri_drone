"""Disarmed SITL storage experiments with isolated sets of archived selectors."""

import argparse
import importlib.util
import json
import struct
from hashlib import sha256
from math import isclose, isfinite
from pathlib import Path

from quiver.parameter_review import BASE, PARAMS, fragment, overlay_report
from quiver.sitl_review import RECORDS, run_host, selection

GROUPS = {
    "planner": ("OA_TYPE",),
    "sensors": ("PRX2_TYPE", "RNGFND1_TYPE"),
    "bus": ("CAN_P1_DRIVER", "CAN_D1_PROTOCOL"),
}


def records():
    selection(expanded=True)  # checks the archive hashes
    return {p.name: fragment(p.read_text()) for p in PARAMS.glob("*.param")}


def trials():
    data = records()
    all_values = data[BASE] | data["params-object-avoidance.param"]
    groups = {
        k: {name: float(all_values[name]) for name in names}
        for k, names in GROUPS.items()
    }
    return {
        "default": {},
        **groups,
        "combined": {k: v for g in groups.values() for k, v in g.items()},
    }


def evaluate(samples):
    archive = records()
    names = set().union(*(row.keys() for row in archive.values()))
    expected = trials()
    if samples.keys() != expected.keys():
        raise ValueError("incomplete set of selector trials")
    for group, values in expected.items():
        row = samples[group]
        if (
            row["armed"] is not False
            or row["standby_confirmed"] is not True
            or row["types"].keys() != row["received"].keys()
            or set(row["received"]) - names
            or not all(isfinite(x) for x in row["received"].values())
            or row["missing"] != sorted(names - row["received"].keys())
            or any(row["received"].get(k) != v for k, v in values.items())
        ):
            raise ValueError("invalid inventory or selector readback")
    missing = samples["default"]["missing"]
    details = []
    for key in missing:
        seen = [g for g, r in samples.items() if key in r["received"]]
        types = {samples[g]["types"][key] for g in seen}
        if len(types) > 1:
            raise ValueError("inconsistent readback type")
        details.append(
            {"name": key, "seen": seen, "storage_type": next(iter(types), None)}
        )
    return details


def encoding(samples):
    """Check all archived values against observed storage types, without sending settings."""
    evaluate(samples)
    data = records()
    for entry in overlay_report(data):
        if entry["conflicts"]:
            raise ValueError("ambiguous profile overlays")
        values = data[BASE].copy()
        for filename in entry["overlays"]:
            values.update(data[filename])
        group = "combined" if values["OA_TYPE"] else "sensors + bus"
        types = (
            samples["combined"]["types"]
            if group == "combined"
            else samples["sensors"]["types"] | samples["bus"]["types"]
        )
        missing = sorted(values.keys() - types.keys())
        lost, rounded = [], []
        for key in values.keys() & types.keys():
            number, code = values[key], types[key]
            if code == 9:
                (converted,) = struct.unpack("<f", struct.pack("<f", float(number)))
                if not isclose(converted, float(number), rel_tol=1e-6, abs_tol=1e-10):
                    lost.append(key)
                if converted != number:
                    rounded.append(key)
            else:
                width = {2: 8, 4: 16, 6: 32}[code]
                if int(number) != number or not -(2 ** (width - 1)) <= number < 2 ** (
                    width - 1
                ):
                    lost.append(key)
        yield {
            "overlays": " + ".join(entry["overlays"]) or "none",
            "evidence": group,
            "entries": len(values),
            "unknown": " ".join(missing),
            "storage_flags": " ".join(sorted(lost)),
            "float32_rounding": len(rounded),
        }


def run(host, dialect, out):
    out.mkdir(parents=True)
    spec = importlib.util.spec_from_file_location("sitl_dialect", dialect)
    mav = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mav)
    samples = {}
    for i, (name, values) in enumerate(trials().items()):
        sample = run_host(host, mav, values, out / name, 130 + i, inventory=True)
        print(name, len(sample["received"]), sample["missing"], flush=True)
        samples[name] = sample
    result = {
        "scope": "Fresh disarmed SITL starts. No target, bus peer or flight test.",
        "revision": json.loads((RECORDS / "firmware.json").read_text())[
            "reported_revision"
        ],
        "binary_sha256": sha256(host.read_bytes()).hexdigest(),
        "selectors": trials(),
        "observations": evaluate(samples),
        "samples": samples,
    }
    (out / "groups.json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("binary", type=Path)
    cli.add_argument("dialect", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    opt = cli.parse_args()
    run(opt.binary.resolve(), opt.dialect.resolve(), opt.output.resolve())
