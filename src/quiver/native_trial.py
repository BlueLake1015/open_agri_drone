"""Generate and independently check an editable main PCB comparison. Never edit the source."""
import argparse
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from quiver.board_proofs import proof
from quiver.board_review import connectivity, count_findings
from quiver.board_spacing import generate, merge_zones, SOURCE, MOVES
from quiver.bom import REPO_ROOT
from quiver.fabrication_review import check_drill

R8 = {"ALTIUM_VALUE": ("10K", "100K"), "MPN": ("RC0805FR-0710KL", "RC0805FR-07100KL"),
      "SUPPLIER PART NUMBER": ("603-RC0805FR-0710KL", "603-RC0805FR-07100KL"),
      "PRICE": ("0.1", "")}


def reconcile(text):
    """Use the displayed 100k as one hypothesis. Discard its stale supplier price."""
    blocks = [b for b in re.findall(r'^\t\((?:symbol|footprint)\b.*?^\t\)$', text, re.M | re.S)
              if '(property "Reference" "R8"' in b]
    if len(blocks) != 1 or '(property "Value" "100k"' not in blocks[0]:
        raise ValueError("unexpected R8 instance")
    revised = blocks[0]
    for key, (old, new) in R8.items():
        field = f'(property "{key}" "{old}"'
        if revised.count(field) != 1:
            raise ValueError(f"unexpected R8 {key}")
        revised = revised.replace(field, f'(property "{key}" "{new}"')
    return text.replace(blocks[0], revised)


def drill_commands(cli, path, output, layers=6):
    subprocess.run([cli, "pcb", "export", "drill", "--excellon-separate-th",
                    "-o", str(output)+"/", path], check=True)
    records = {}
    for kind in ("PTH", "NPTH"):
        file, = output.glob(f"*-{kind}.drl")
        raw = file.read_text()
        hits = check_drill(raw, kind, layers)
        commands = "\n".join(line for line in raw.splitlines() if not line.startswith(";"))
        records[kind] = dict(hits=hits, command_sha256=sha256(commands.encode()).hexdigest())
    return records


def verify_moves(base, trial):
    def positions(folder):
        with (folder/"placement-review.csv").open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        if len(rows) != len({r["Ref"] for r in rows}):
            raise ValueError("duplicate placement")
        return {r["Ref"]: r for r in rows}

    before, after = positions(base), positions(trial)
    if before.keys() != after.keys() or not MOVES.keys() <= before.keys():
        raise ValueError("placement inventory changed")
    for ref, row in before.items():
        revised = after[ref]
        dx, dy = MOVES.get(ref, (0, 0))
        if (any(row[k] != revised[k] for k in row if k not in ("PosX", "PosY"))
                or abs(float(revised["PosX"])-float(row["PosX"])-dx) > 1e-6
                or abs(float(revised["PosY"])-float(row["PosY"])+dy) > 1e-6):
            raise ValueError(f"{ref}: unexpected placement change")
    return len(before)


def recorded_fills(rebuilt):
    folder = REPO_ROOT/"verification/clearance-study"
    digest = json.loads((folder/"candidate.json").read_text())["layout_sha256"]
    archived = gzip.decompress((folder/"3310-zones.txt.gz").read_bytes()).decode()
    result = merge_zones(rebuilt, archived)
    if sha256(result.encode()).hexdigest() != digest:
        raise ValueError("the candidate layout differs from the recorded revision")
    return result


def run(cli, output, recorded=False):
    generate(cli, output)
    folder = output/"main_pcb"
    layout, = folder.glob("*.kicad_pcb")
    source = SOURCE/layout.name
    schematic = layout.with_suffix(".kicad_sch")
    table = folder/"fp-lib-table"
    old = '(type "EasyEDA / JLCEDA Pro")(uri "${KIPRJMOD}/EasyEDA_Lib/EasyEDA_Lib.elibz")'
    if table.read_text().count(old) != 1 or not (folder/"EasyEDA.pretty").is_dir():
        raise ValueError("expected exported native library")
    (folder/"REVIEW_ONLY.md").write_text(
        "# HOLD for review only\n\nThis separate candidate uses the native library export, "
        "seven placement changes and an unapproved R8 100 kΩ metadata trial. "
        "See ../candidate.json for verification. The spacing reports precede the R8 trial. "
        "No fabrication, population or procurement approval.\n")
    table.write_text(table.read_text().replace(old, '(type "KiCad")(uri "${KIPRJMOD}/EasyEDA.pretty")'))
    for path in (layout, schematic):
        path.write_text(reconcile(path.read_text()))
    if recorded:
        layout.write_text(recorded_fills(layout.read_text()))
    summary = dict(status="HOLD", layout_sha256=sha256(layout.read_bytes()).hexdigest(),
                   schematic_sha256=sha256(schematic.read_bytes()).hexdigest(),
                   r8_trial="100k, pending designer confirmation", offsets_mm=MOVES)
    for check, args, path in [("erc", ["sch", "erc"], schematic),
                              ("drc", ["pcb", "drc", "--schematic-parity", "--all-track-errors"], layout)]:
        report = output/f"candidate-{check}.json"
        subprocess.run([cli, *args, "--format", "json", "-o", report, path], check=True)
        result = json.loads(report.read_text())
        if Path(result["source"]).name != path.name or count_findings(result, check):
            raise ValueError(f"inspect {report}")
        summary[check] = "no errors or warnings"
    with TemporaryDirectory(dir=output) as temp:
        tmp = Path(temp)
        netlist = tmp/"trial.xml"
        subprocess.run([cli, "sch", "export", "netlist", "--format", "kicadxml",
                        "-o", netlist, schematic], check=True)
        summary["connectivity"] = connectivity(netlist)
        if summary["connectivity"] != json.loads((REPO_ROOT/"verification/connectivity.json").read_text())["main_pcb"]:
            raise ValueError("netlist changed")
        for path, dest in [(source, tmp/"reference"), (layout, output/"candidate")]:
            proof(cli, path, dest)
            record = drill_commands(cli, path, dest)
            if record != summary.setdefault("drills", record):
                raise ValueError("drill commands changed")
        summary["placements"] = verify_moves(tmp/"reference", output/"candidate")
    (output/"candidate.json").write_text(json.dumps(summary, indent=2)+"\n")
    print(summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", default="kicad-cli")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--recorded-fills", action="store_true", help="restore the archived candidate fill polygons")
    args = parser.parse_args()
    run(args.cli, args.output, args.recorded_fills)
