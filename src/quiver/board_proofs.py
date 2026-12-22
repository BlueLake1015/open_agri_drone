"""Generate PCB inspection drawings and independently check the placement exports."""
import argparse
import csv
from hashlib import sha256
from math import isclose, remainder
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

from quiver.bom import REPO_ROOT, load_bom
from quiver.variant import compatibility


def check_positions(layout, rows):
    """KiCad 9 absolute origin, mm, unmirrored X, negative board Y, both sides."""
    expected = {}
    blocks = re.findall(r'^\t\(footprint .*?^\t\)$', layout, re.M | re.S)
    for block in blocks:
        if re.search(r'^\t\t\(attr [^)]*exclude_from_pos_files', block, re.M):
            continue
        ref, = re.findall(r'\(property "Reference" "([^"]+)"', block)
        layer = re.search(r'^\t\t\(layer "([FB]).Cu"\)', block, re.M)
        x, y, angle = re.search(r'^\t\t\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\)', block, re.M).groups()
        if ref in expected or not layer:
            raise ValueError(f"{ref}: duplicated or unsupported placement")
        expected[ref] = float(x), -float(y), float(angle or 0), {"F": "top", "B": "bottom"}[layer[1]]
    if not expected or len(rows) != len(expected):
        raise ValueError(f"expected {len(expected)} footprints, found {len(rows)} placements")
    for row in rows:
        ref = row["Ref"]
        if ref not in expected:
            raise ValueError(f"{ref}: extra or repeated placement")
        x, y, angle, side = expected.pop(ref)
        if (row["Side"] != side or not isclose(float(row["PosX"]), x, abs_tol=1e-6)
                or not isclose(float(row["PosY"]), y, abs_tol=1e-6)
                or abs(remainder(float(row["Rot"])-angle, 360)) > 1e-6):
            raise ValueError(f"{ref}: placement differs from PCB")
    return len(blocks) - len(rows)


def proof(cli, source, directory):
    directory.mkdir()
    with TemporaryDirectory() as work:
        temp = Path(work)

        def export(*args):
            subprocess.run([cli, "pcb", "export", *args, source], check=True, stdout=subprocess.DEVNULL)

        export("pos", "--format", "csv", "--units", "mm", "--side", "both", "-o", temp / "pos.csv")
        with (temp / "pos.csv").open(newline="", encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        skipped = check_positions(source.read_text(), rows)
        with (directory / "placement-review.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=[*rows[0], "review"], lineterminator="\n")
            writer.writeheader()
            writer.writerows(r | {"review": "position checked, population unapproved"} for r in rows)
        report = directory / "holes.rpt"
        export("drill", "--excellon-separate-th", "--generate-map", "--map-format", "svg",
               "--generate-report", "--report-path", report.resolve(), "-o", str(temp)+"/")
        counts = dict(re.findall(r"Total (plated|unplated) holes count (\d+)", report.read_text()))
        if not counts or len(list(temp.glob("*.svg"))) < 1:
            raise ValueError("missing drill totals or maps")
        for path in temp.glob("*.svg"):
            shutil.copyfile(path, directory / path.name)
        for side in "FB":
            export("svg", "--mode-single", "--page-size-mode", "2", "--exclude-drawing-sheet",
                   "--layers", f"{side}.Fab,{side}.SilkS,Edge.Cuts", "--sketch-pads-on-fab-layers",
                   "--crossout-DNP-footprints-on-fab-layers", "-o", directory / f"{side}.svg")
        for path in directory.glob("*.svg"):
            root = ElementTree.parse(path).getroot()
            if not root.tag.endswith("svg") or not root.findall(".//{*}path"):
                raise ValueError(f"{path}: empty plot")
    return [len(rows), skipped, counts.get("plated", ""), counts.get("unplated", "")]


def generate(cli, output):
    version = subprocess.check_output([cli, "version"], text=True).strip()
    if not version.startswith("9."):
        raise ValueError("KiCad 9 required")
    boards = load_bom().by_id()
    output.mkdir(exist_ok=False, parents=True)
    records = []
    for key, entry in compatibility()["board_models"].items():
        source = REPO_ROOT / boards[key].design_ref / entry["layout"]
        digest = sha256(source.read_bytes()).hexdigest()
        if digest != entry["layout_sha256"]:
            raise ValueError(f"{key}: changed layout requires a fresh review")
        records.append([key, version, digest, *proof(cli, source, output / key)])
    (output / "README.md").write_text(
        "# Inspection copies only\n\nFront and back overlay fabrication and silkscreen layers "
        "in the same board view. Back is unmirrored. Placements include DNP and other "
        "exported footprints. Coordinates are absolute millimetres. Population, rotations "
        "for assembly machines, plated finishes and package fit remain unapproved. "
        "Do not order from these files.\n")
    with (output / "proofs.csv").open("w", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["id", "kicad", "layout_sha256", "positions", "excluded", "plated", "unplated"])
        writer.writerows(records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", default="kicad-cli")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    generate(args.cli, args.output)
