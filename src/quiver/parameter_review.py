"""Offline comparison of archived parameter fragments to source documentation."""
from __future__ import annotations

import argparse
from decimal import Decimal
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from quiver.bom import REPO_ROOT
from quiver.firmware_source import RECORDS, SOURCE, verify

PARAMS = REPO_ROOT / "docs/Operations/firmware/parameters"
BASE = "standard-params.param"


def fragment(text):
    result = {}
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Z][A-Z_0-9]{0,15}),([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)", line)
        if not match or match[1] in result:
            raise ValueError(f"invalid or duplicate parameter on line {number}")
        result[match[1]] = Decimal(match[2])
    if not result:
        raise ValueError("empty parameter fragment")
    return result


def compare(value, spec):
    if spec is None:
        return ["absent from source documentation"]
    notes = []
    if "Range" in spec:
        limits = spec["Range"]
        if not Decimal(limits["low"]) <= value <= Decimal(limits["high"]):
            notes.append("outside documented range")
    if spec.get("Values") and value not in {Decimal(k) for k in spec["Values"]}:
        notes.append("not among listed examples or options")
    if spec.get("Bitmask"):
        mask = sum(1 << int(i) for i in spec["Bitmask"])
        if value != value.to_integral_value() or not 0 <= value <= mask or int(value) & ~mask:
            notes.append("undocumented bit selection")
    return notes


def overlay_report(fragments):
    base = fragments[BASE]
    extras = sorted(set(fragments)-{BASE})
    reports = []
    for count in range(len(extras)+1):
        for names in combinations(extras, count):
            extra = {}
            conflicts = set()
            for name in names:
                for key, value in fragments[name].items():
                    if key in extra and extra[key] != value:
                        conflicts.add(key)
                    extra[key] = value
            reports.append(dict(overlays=list(names), unique_names=len(base.keys() | extra.keys()),
                                overrides=sorted(k for k in base.keys() & extra.keys() if base[k] != extra[k]),
                                conflicts=sorted(conflicts)))
    return reports


def audit(python, *, context=False):
    firmware = json.loads((RECORDS / "firmware.json").read_text())
    verify(SOURCE, firmware, json.loads((RECORDS / "firmware-source.json").read_text()))
    fragments = {p.name: fragment(p.read_text()) for p in sorted(PARAMS.glob("*.param"))}
    if set(fragments) != {Path(k).name for k in firmware["files"] if k.endswith(".param")}:
        raise ValueError("parameter inventory changed")
    hashes = {k: sha256((PARAMS / k).read_bytes()).hexdigest() for k in fragments}
    if any(firmware["files"]["parameters/"+k] != digest for k, digest in hashes.items()):
        raise ValueError("archived parameter file changed")
    with TemporaryDirectory() as work:
        script = SOURCE / "Tools/autotest/param_metadata/param_parse.py"
        subprocess.run([python, "-B", "-E", "-s", script, "--vehicle", "ArduCopter",
                        "--format", "json"], check=True, cwd=work)
        raw = (Path(work) / "apm.pdef.json").read_bytes()
    catalog = {}
    for group, items in json.loads(raw).items():
        if group != "json":
            if catalog.keys() & items.keys():
                raise ValueError("ambiguous parameter documentation")
            catalog.update(items)
    issues = []
    for name, items in fragments.items():
        for key, value in items.items():
            for note in compare(value, catalog.get(key)):
                issues.append(dict(file=name, parameter=key, finding=note))
    result = dict(revision=firmware["reported_revision"], metadata_sha256=sha256(raw).hexdigest(),
                  documented_names=len(catalog), file_sha256=hashes,
                  entries={name: len(items) for name, items in fragments.items()},
                  combinations=overlay_report(fragments), review=issues)
    if context:
        from quiver.parameter_context import review
        result["source_context"] = review(SOURCE, catalog, fragments, issues, BASE)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", type=Path, default=Path(sys.executable),
                        help="interpreter with the upstream parser dependencies")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--context", action="store_true", help="compare pinned multicopter ranges and definitions")
    args = parser.parse_args()
    result = audit(args.python.absolute(), context=args.context)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2)
        file.write("\n")
    print(f"{len(result['review'])} metadata differences, source comparison only")
    if args.context:
        print("Unresolved in pinned source review", ", ".join(result["source_context"]["unresolved"]))
    raise SystemExit(int(bool(result["review"] or any(r["conflicts"] for r in result["combinations"]))))
