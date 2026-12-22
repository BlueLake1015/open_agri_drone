"""Compare pad definitions for current KiCad footprint warnings, without modifying boards."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from decimal import Decimal
from hashlib import sha256
from math import hypot
from pathlib import Path
import re
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]


def pads(text):
    """KiCad 9 FootprintSave produces tab-indented, local-frame library files."""
    result = []
    for match in re.finditer(r'^\t\(pad .*?^\t\)$', text, re.M | re.S):
        block = re.sub(r'\n\t\t\(uuid "[^"]+"\)', '', match[0])
        position = re.search(r'^\t\t\(at ([-.\d]+) ([-.\d]+)', block, re.M)
        if not position:
            raise ValueError("unrecognized pad position")
        # Retain rotation, drill, layers, shape, size and all other pad fields.
        definition = block[:position.start(1)] + block[position.end(2):]
        result.append((definition, Decimal(position[1]), Decimal(position[2])))
    if not result or len(result) != text.count('\n\t(pad '):
        raise ValueError("expected complete KiCad 9 pad blocks")
    return sorted(result)


def compare(board, library):
    """Classify exact matches separately from any coordinate differences."""
    left, right = pads(board), pads(library)
    if left == right:
        return "identical pad blocks", 0
    if [p[0] for p in left] != [p[0] for p in right]:
        return "different pad definitions", None
    # Match exact duplicates first. Never guess which of two identical
    # unnumbered pads moved when both positions changed.
    a = list((Counter(left) - Counter(right)).elements())
    b = list((Counter(right) - Counter(left)).elements())
    if len(set(p[0] for p in a)) != len(a):
        return "ambiguous pad correspondence", None
    delta = max(abs(p[i] - q[i]) for p, q in zip(a, b) for i in (1, 2))
    return "pad coordinates differ", delta * 1_000_000


def library_path(directory, nickname):
    table = (directory / "fp-lib-table").read_text(encoding="utf-8")
    entries = re.findall(r'\(name "([^"]+)"\).*?\(uri "\$\{KIPRJMOD\}/([^"]+)"\)', table)
    relative = dict(entries).get(nickname)
    if not relative:
        raise ValueError(f"{directory.name}: missing project library {nickname}")
    path = (directory / relative).resolve()
    if not path.is_relative_to(directory.resolve()) or not path.exists():
        raise ValueError(f"{nickname}: invalid project library path")
    return path


def serialize(writer, footprint, directory):
    directory.mkdir()
    writer.FootprintSave(str(directory), footprint)
    path, = directory.glob("*.kicad_mod")
    return path.read_text(encoding="utf-8")


def pad_layers(footprint):
    """Check layer sets before FootprintSave can expand F&B.Cu to *.Cu."""
    counts = Counter()
    for pad in footprint.Pads():
        layers = pad.GetLayerSet()
        if footprint.IsFlipped():
            layers.FlipStandardLayers()
        counts[pad.GetNumber(), pad.GetAttribute(), layers.FmtHex()] += 1
    return counts


def review(findings, output):
    import pcbnew

    if not pcbnew.GetBuildVersion().startswith("9."):
        raise ValueError("requires KiCad 9 Python bindings")
    with findings.open(encoding="utf-8", newline="") as stream:
        issues = [row for row in csv.DictReader(stream) if row["rule"] == "lib_footprint_mismatch"]
    boards = {}
    writer = pcbnew.PCB_IO_KICAD_SEXPR()
    rows = []
    with TemporaryDirectory() as temp:
        for index, issue in enumerate(issues):
            name = issue["board"]
            directory = (ROOT / "src/pcb" / name).resolve()
            if directory.parent != (ROOT / "src/pcb").resolve():
                raise ValueError("unknown board directory")
            if name not in boards:
                path, = directory.glob("*.kicad_pcb")
                boards[name] = pcbnew.LoadBoard(str(path))
            ref = issue["affected_items"].removeprefix("Footprint ")
            placed = boards[name].FindFootprintByReference(ref)
            if not placed:
                raise ValueError(f"{name}: no such reference {ref}")
            lib = str(placed.GetFPID().GetLibNickname())
            part = str(placed.GetFPID().GetLibItemName())
            original = pcbnew.FootprintLoad(str(library_path(directory, lib)), part)
            if not original:
                raise ValueError(f"{name}: missing footprint {lib}:{part}")
            layers_match = pad_layers(placed) == pad_layers(original)
            actual = serialize(writer, placed, Path(temp) / f"board{index}.pretty")
            expected = serialize(writer, original, Path(temp) / f"library{index}.pretty")
            if len(pads(actual)) != len(placed.Pads()) or len(pads(expected)) != len(original.Pads()):
                raise ValueError(f"{name}: incomplete pad export for {ref}")
            status, delta = compare(actual, expected)
            if not layers_match:
                status, delta = "different pad layer sets before export", None
            rows.append([name, ref, lib, part, len(pads(actual)), status, delta])
    output.parent.mkdir(exist_ok=True, parents=True)
    with output.open("w", newline="", encoding="utf-8") as stream:
        report = csv.writer(stream, lineterminator="\n")
        report.writerow(["board", "ref", "library", "footprint", "pads", "result", "max_axis_delta_nm"])
        report.writerows(rows)
    print(f"Compared {len(rows)} footprint pairs. See {output}")


def nearby_drills(regions, drills):
    """Report XY proximity only. A second distance helps expose ambiguous matches."""
    for row in regions:
        if (row["left"], row["right"]) != ("2311_main_pcb_mount-1", "3310_main_pcb-1"):
            continue
        x, y = [(float(row[f"{a}min_mm"]) + float(row[f"{a}max_mm"])) / 2 for a in "xy"]
        first, second = sorted((hypot(px - x, py - y), ref, pin) for px, py, ref, pin in drills)[:2]
        yield [row["region"], row["right_solid"], round(x, 7), round(y, 7), first[1], first[2],
               round(first[0], 7), round(second[0], 7)]


def mount_review(regions, output):
    import pcbnew
    import yaml

    entry = yaml.safe_load((ROOT / "bom/compatibility.yaml").read_text())["board_models"]["3310"]
    path = ROOT / "src/pcb/main_pcb" / entry["layout"]
    if sha256(path.read_bytes()).hexdigest() != entry["layout_sha256"]:
        raise ValueError("review the changed 3310 layout datum")
    board = pcbnew.LoadBoard(str(path))
    dx, dy, _ = entry["layout_to_step_mm"]
    # Board Y is down. The placed assembly translates 3310 only in Z.
    drills = [(pcbnew.ToMM(p.GetPosition().x) + dx, dy - pcbnew.ToMM(p.GetPosition().y),
               p.GetParentFootprint().GetReference(), p.GetNumber())
              for p in board.GetPads() if p.GetDrillSize().x > 0]
    with regions.open(newline="", encoding="utf-8") as stream:
        rows = list(nearby_drills(csv.DictReader(stream), drills))
    with output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["region", "board_solid", "box_center_x_mm", "box_center_y_mm",
                         "nearest_ref", "nearest_pad", "distance_mm", "second_distance_mm"])
        writer.writerows(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--findings", type=Path, default=ROOT / "build/board-audit/findings.csv")
    parser.add_argument("--output", type=Path, default=ROOT / "build/board-audit/pads.csv")
    parser.add_argument("--regions", type=Path, help="fit-review regions.csv for main mount proximity")
    args = parser.parse_args()
    review(args.findings, args.output)
    if args.regions:
        mount_review(args.regions, args.output.with_name("mount-drills.csv"))
