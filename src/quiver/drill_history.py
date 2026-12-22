"""Reconcile reference battery connector drills with both archived KiCad PTH files."""
import argparse
import csv
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from quiver.bom import REPO_ROOT
from quiver.pcb_sourcing import connector_pads

BOARD = REPO_ROOT / "src/pcb/battery_pcb"
PTH = "Front_PCB-PTH.drl"


def parse_pth(text):
    """Read the absolute metric KiCad subset here. Reject slots and modal coordinates."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if ("; #@! TF.FileFunction,Plated,1,4,PTH" not in lines or
            "; FORMAT={-:-/ absolute / metric / decimal}" not in lines):
        raise ValueError("expected absolute metric plated drill file")
    data = [line for line in lines if not line.startswith(";")]
    split = data.index("%")
    if data[:3] != ["M48", "FMAT,2", "METRIC"] or data[split + 1:split + 3] != ["G90", "G05"] or data[-1] != "M30":
        raise ValueError("unexpected KiCad drill format")
    tools = {}
    for entry in data[3:split]:
        match = re.fullmatch(r"(T\d+)C(\d+\.\d+)", entry)
        if not match or match[1] in tools or Decimal(match[2]) <= 0:
            raise ValueError("invalid or duplicate drill tool")
        tools[match[1]] = Decimal(match[2])
    holes = {}
    tool = None
    for entry in data[split + 3:-1]:
        if entry in tools:
            tool = tools[entry]
            continue
        match = re.fullmatch(r"X(-?\d+\.\d+)Y(-?\d+\.\d+)", entry)
        if tool is None or not match:
            raise ValueError("unrecognized drill operation")
        xy = tuple(map(Decimal, match.groups()))
        if xy in holes:
            raise ValueError("duplicate drill location")
        holes[xy] = tool
    if not holes:
        raise ValueError("empty drill file")
    return holes


def locations(layout):
    """Apply the reference board plot datum, then round to KiCad's metric export grid."""
    origin, = re.findall(r'\(aux_axis_origin ([-\d.]+) ([-\d.]+)\)', layout)
    ox, oy = map(Decimal, origin)
    result = {}
    for ref, block, points, diameters in connector_pads(layout):
        # The installed connectors are unrotated on the top face.
        if '(layer "F.Cu")' not in block.split("(uuid", 1)[0]:
            raise ValueError("unexpected battery connector side")
        at, = re.findall(r'^\t\t\(at ([-\d.]+) ([-\d.]+)\)$', block, re.M)
        x, y = map(Decimal, at)
        for (pin, dx, dy), diameter in zip(points, diameters, strict=True):
            xy = (round(x - ox + Decimal(str(dx)), 3), round(oy - y - Decimal(str(dy)), 3))
            if xy in result:
                raise ValueError("multiple pads at one drill position")
            result[xy] = ref, pin, diameter
    if len(result) != 120:
        raise ValueError("incomplete connector pattern")
    return result


def compare(layout, current, archives):
    pads = locations(layout)
    if any(current.get(xy) != pad[2] for xy, pad in pads.items()):
        raise ValueError("connector drill differs from active layout")
    records = []
    for version, archive in archives.items():
        for ref in ("J9", "J10"):
            xy = {pos for pos, pad in pads.items() if pad[0] == ref}
            shared = xy & archive.keys()
            records.append(dict(version=version, ref=ref, active_holes=len(xy),
                                same_position=len(shared), missing_positions=len(xy - shared),
                                changed_diameters=sum(archive[p] != current[p] for p in shared),
                                archived_mm=" / ".join(map(str, sorted({archive[p] for p in shared}))),
                                active_mm=" / ".join(map(str, sorted({current[p] for p in xy}))),
                                all_pth_match=archive == current))
    return records


def review(cli, output):
    layout = BOARD / "Front_PCB.kicad_pcb"
    archives = {}
    digests = {}
    for version in ("V1.2", "V1.3"):
        path = BOARD / "production" / f"Front_PCB_{version}.zip"
        digests[version] = sha256(path.read_bytes()).hexdigest()
        with ZipFile(path) as archive:
            if archive.namelist().count(PTH) != 1:
                raise ValueError("expected one archived PTH file")
            archives[version] = parse_pth(archive.read(PTH).decode("ascii"))
    with TemporaryDirectory() as temp:
        subprocess.run([cli, "pcb", "export", "drill", "--format", "excellon",
                        "--drill-origin", "plot", "--excellon-units", "mm",
                        "--excellon-separate-th", "-o", temp + "/", layout], check=True)
        current = parse_pth((Path(temp) / PTH).read_text(encoding="ascii"))
    rows = compare(layout.read_text(encoding="utf-8"), current, archives)
    for row in rows:
        row.update(archive_sha256=digests[row["version"]], current_pth_count=len(current),
                   archived_pth_count=len(archives[row["version"]]))
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Recorded {len(rows)} historical comparisons in {output}. Finished holes remain unverified.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", default="kicad-cli")
    parser.add_argument("--output", type=Path, default=REPO_ROOT / "build/board-audit/drill-history.csv")
    args = parser.parse_args()
    review(args.cli, args.output)
