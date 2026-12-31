"""Audit the four PT3 board projects with KiCad, without changing their rules."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from xml.etree import ElementTree

from quiver.review.circuit import audit as circuit_audit
from quiver.review.harness import audit_harness
from quiver.review.sourcing import write_sourcing
from quiver.review.inventory import project_courtyards, write_inventory
from quiver.bom import REPO_ROOT, Bom, load_bom


def findings(report: dict, check: str) -> list[dict]:
    """ERC groups records by sheet. DRC has three independent lists."""
    if not {"error", "warning"} <= set(report["included_severities"]):
        raise ValueError("incomplete severity selection")
    if check == "erc":
        if not report["sheets"]:
            raise ValueError("missing schematic sheets")
        groups = [sheet["violations"] for sheet in report["sheets"]]
    elif check == "drc":
        groups = [report[name] for name in ("violations", "unconnected_items", "schematic_parity")]
    else:
        raise ValueError(f"unknown check {check}")
    return [item for group in groups for item in group]


def count_findings(report: dict, check: str) -> Counter:
    counts = Counter(item["severity"] for item in findings(report, check))
    if counts.keys() - {"warning", "error"}:
        raise ValueError(f"unexpected severities: {sorted(counts)}")
    return counts


LIBRARY_RULES = {
    "lib_footprint_issues", "footprint_link_issues", "lib_symbol_issues",
    "lib_footprint_mismatch", "lib_symbol_mismatch",
}


def inventory(directory: Path) -> None:
    """Keep KiCad's library messages verbatim, without inferring part counts."""
    rules = Counter()
    libraries = Counter()
    details = []
    for path in sorted(directory.glob("*.json")):
        if path.name == "courtyards.json":
            continue
        board, check = path.stem.rsplit("-", 1)
        report = json.loads(path.read_text(encoding="utf-8"))
        for item in findings(report, check):
            key = (board, check, item["severity"], item["type"])
            rules[key] += 1
            descriptions = " | ".join(obj["description"] for obj in item.get("items", []))
            details.append((*key, descriptions, item.get("description", "")))
            if item["type"] in LIBRARY_RULES:
                libraries[(*key, item["description"])] += 1
    columns = ["board", "check", "severity", "rule"]
    with (directory / "findings.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow([*columns, "affected_items", "message"])
        writer.writerows(sorted(details))
    for name, counts, header in (
        ("rules", rules, columns),
        ("libraries", libraries, columns + ["message"]),
    ):
        with (directory / f"{name}.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow([*header, "count"])
            writer.writerows([*key, qty] for key, qty in sorted(counts.items()))


def connectivity(path: Path) -> dict:
    """Compare named nets and pin membership independently of XML order and timestamps."""
    nets = ElementTree.parse(path).findall("./nets/net")
    records = sorted((net.attrib["name"], node.attrib["ref"], node.attrib["pin"])
                     for net in nets for node in net.findall("node"))
    if not records or len({(ref, pin) for _, ref, pin in records}) != len(records):
        raise ValueError(f"{path}: empty or repeated netlist pins")
    data = json.dumps(records, separators=(",", ":")).encode()
    return {"nets": len(nets), "pins": len(records), "sha256": sha256(data).hexdigest()}


def audit(cli: str, output: Path, bom: Bom | None = None) -> int:
    selected = bom or load_bom()
    boards = [item for item in selected.items() if item.sourcing == "pcb-assembly"]
    if bom is None:
        projects = sorted((REPO_ROOT / "src/pcb").glob("*/*.kicad_pro"))
    else:
        projects = sorted(p for item in boards
                          for p in (REPO_ROOT / item.design_ref).glob("*.kicad_pro"))
    if len(projects) != 4 or len(boards) != 4 or {p.parent for p in projects} != {
        REPO_ROOT / board.design_ref for board in boards
    }:
        raise ValueError("expected the four PT3 board projects from the BOM")
    output.mkdir(parents=True, exist_ok=True)
    baseline = json.loads((REPO_ROOT / "verification/baselines/connectivity.json").read_text())
    changed = []
    total = Counter()
    versions = set()
    rows = []
    # Read only reports from this run. A failed CLI must never reuse old output.
    with tempfile.TemporaryDirectory(dir=output) as temp:
        for project in projects:
            name = project.parent.name
            netlist = Path(temp) / f"{name}.xml"
            subprocess.run([cli, "sch", "export", "netlist", "--format", "kicadxml",
                            "-o", str(netlist), str(project.with_suffix(".kicad_sch"))], check=True)
            if connectivity(netlist) != baseline[name]:
                changed.append(name)
            for kind, check, extension, options in [
                ("sch", "erc", ".kicad_sch", []),
                ("pcb", "drc", ".kicad_pcb", ["--schematic-parity", "--all-track-errors"]),
            ]:
                source = project.with_suffix(extension)
                path = Path(temp) / f"{name}-{check}.json"
                args = [cli, kind, check, *options, "--format", "json", "-o", str(path), str(source)]
                subprocess.run(args, check=True, stdout=subprocess.DEVNULL)
                report = json.loads(path.read_text(encoding="utf-8"))
                if Path(report["source"]).name != source.name:
                    raise ValueError(f"wrong source in {path.name}")
                versions.add(report["kicad_version"])
                counts = count_findings(report, check)
                total.update(counts)
                rows.append(f"{name:14} {check.upper()}  {counts['error']:3} errors  {counts['warning']:4} warnings")
        inventory(Path(temp))
        archives = {Path(b.design_ref).name: REPO_ROOT / b.production_bom if b.production_bom else None
                    for b in boards}
        resistor_flags = write_inventory(Path(temp), archives)
        battery, = [p for p in projects if p.parent.name == "battery_pcb"]
        board_counts = {Path(b.design_ref).name: b.qty for b in boards}
        sourcing, drill_flags = write_sourcing(Path(temp), battery.with_suffix(".kicad_pcb"), board_counts)
        harness = audit_harness(Path(temp), selected)
        layouts = {p.parent.name: p.with_suffix(".kicad_pcb") for p in projects}
        circuit_flags, ties = circuit_audit(Path(temp), layouts)
        with (Path(temp) / "harness-stock.csv").open(newline="", encoding="utf-8") as stream:
            short = sum(r["review"] == "below longest cut" for r in csv.DictReader(stream))
        with (Path(temp) / "harness-terminals.csv").open(newline="", encoding="utf-8") as stream:
            terminal_flags = {r["id"] for r in csv.DictReader(stream)
                              if r["review"] != "nominal text matches only"}
        main, = [p for p in projects if p.parent.name == "main_pcb"]
        projected = project_courtyards(cli, main, Path(temp))
        for path in Path(temp).iterdir():
            path.replace(output / path.name)
    result = [
        f"KiCad {', '.join(sorted(versions))}",
        *rows,
        "Connectivity changes vs 0369b57: " + (", ".join(changed) or "none"),
        f"Source boards: {total['error']} errors, {total['warning']} warnings",
        f"Separate main-board courtyard projection: {projected} errors",
        f"Battery connectors requiring drill review: {drill_flags}",
        f"Resistor value conflicts with legacy fields: {resistor_flags}",
        f"PCB sourcing: {sourcing['candidate']} candidates, {sourcing['board feature']} board features, "
        f"{sourcing['hold']} on hold, {sourcing['unresolved']} unresolved",
        f"Candidate pad or ratio exceptions: {circuit_flags}",
        f"Harness IDs with documentation flags: {harness}",
        f"Harness IDs requiring conductor or strip review: {len(terminal_flags)}",
        f"Harness kit lengths shorter than a single cut: {short}",
        f"Possible zero-ohm links on both ends of a harness pair: {ties}",
    ]
    text = "\n".join(result) + "\n"
    (output / "summary.txt").write_text(text, encoding="utf-8")
    print(text, end="")
    return int(any((total["error"], changed, projected, harness, drill_flags, resistor_flags,
                    circuit_flags, short, ties, terminal_flags, sourcing["hold"])))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", help="path to kicad-cli (tested on KiCad 9)")
    options = parser.parse_args()
    cli = options.cli or shutil.which("kicad-cli")
    if not cli:
        parser.error("install KiCad 9 or provide --cli")
    try:
        return audit(cli, REPO_ROOT / "build/board-audit")
    except (OSError, ValueError, KeyError, ElementTree.ParseError, subprocess.CalledProcessError) as exc:
        print(f"Board review incomplete: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
