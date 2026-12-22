"""Generate a separate, editable main-board spacing trial using KiCad 9."""
import argparse
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
import uuid

from quiver.board_inventory import overlay
from quiver.board_review import connectivity, count_findings
from quiver.bom import REPO_ROOT
from quiver.footprint_review import library_path

SOURCE = REPO_ROOT / "src/pcb/main_pcb"
LAYOUT = "c220c2c143e1f9cd78727351d09be3e1c4e300849d6404e393bda6036f0cdb82"
# Candidate offsets in KiCad board coordinates, millimetres. C12 and J53 move holes.
MOVES = {"C19": (0.15, 0), "Z1": (-0.15, 0), "LED3": (-0.20, -0.35),
         "C12": (0.28, 0.28), "D6": (-0.04, -0.04), "F7": (0.27, 0.27),
         "J53": (0.45, -0.45)}
ZONES = re.compile(r'^\t\(zone\n.*?^\t\)$', re.M | re.S)


def place_trial(source, library):
    if sha256(source).hexdigest() != LAYOUT:
        raise ValueError("the spacing trial requires the reviewed main layout revision")
    text, added = overlay(source.decode(), library)
    if added != ["C12", "C19", "D6", "J17", "U4"]:
        raise ValueError("unexpected courtyard inventory")
    positions = {}

    def move(match):
        block = match[0]
        ref = re.search(r'\(property "Reference" "([^"]+)"', block)[1]
        at = re.search(r'^\t\t\(at ([\d.]+) ([\d.]+)(?: ([-\d.]+))?\)', block, re.M)
        if ref in MOVES:
            target = [Decimal(v) + Decimal(str(d)) for v, d in zip(at.group(1, 2), MOVES[ref])]
            positions[ref] = list(map(float, target))
            block = block[:at.start(1)] + f"{target[0]} {target[1]}" + block[at.end(2):]
        if ref == "LED3":
            # Keep reference lettering at its old board location, in local axes.
            block = block.replace("(at 0.919239 2.05061 135)", "(at 0.53033 1.944544 135)")
        if ref in added:
            block = re.sub(r'\(layer "User\.[23]"\)', '(layer "F.Fab")', block)
            name = block.split('"')[1].split(':')[1]
            module = (library / (name + ".kicad_mod")).read_text()
            label, = re.findall(r'^\t\(fp_text user "\$\{REFERENCE\}".*?^\t\)\n', module, re.M | re.S)
            label = label.replace("(at 0 0 0)", f"(at 0 0 {at[3] or 0})")
            label = re.sub(r'uuid "[^"]+"', f'uuid "{uuid.uuid4()}"', label)
            index = block.index("\t\t(pad ")
            block = block[:index] + "".join("\t" + line for line in label.splitlines(True)) + block[index:]
        return block

    text = re.sub(r'^\t\(footprint .*?^\t\)$', move, text, flags=re.M | re.S)
    if positions.keys() != MOVES.keys():
        raise ValueError("incomplete placement trial")
    return text, positions, added


def merge_zones(original, refilled):
    """Import only filled zones. pcbnew can rewrite unrelated NPTH layer sets."""
    def key(block):
        return re.search(r'\(uuid "([^"]+)"', block)[1]

    blocks = ZONES.findall(refilled)
    zones = {key(block): block for block in blocks}
    if not zones or len(zones) != len(blocks):
        raise ValueError("missing or duplicate refilled zones")

    def replace(match):
        old = match[0]
        new = zones.pop(key(old), "")
        marker = "\n\t\t(filled_polygon"
        if old.partition(marker)[0] != new.partition(marker)[0]:
            raise ValueError("zone definition changed")
        return new

    result = ZONES.sub(replace, original)
    if zones:
        raise ValueError("extra zones")
    return result


def substrate_change(cli, layout, candidate, output):
    """Compare board-only solids in the original KiCad datum, including drill moves."""
    from quiver.board_fit import compare_body, read_solids

    bodies = []
    for path, name in [(layout, "original"), (candidate, "candidate")]:
        target = output / f"{name}.step"
        subprocess.run([cli, "pcb", "export", "step", "--board-only", "-o", target, path],
                       check=True, stdout=subprocess.DEVNULL)
        body, = read_solids(target)
        bodies.append(body)
    return compare_body(*bodies)


def generate(cli, output):
    import pcbnew

    if not pcbnew.GetBuildVersion().startswith("9."):
        raise ValueError("KiCad 9 Python bindings required")
    output.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(dir=output) as temp:
        library = Path(temp) / "export.pretty"
        subprocess.run([cli, "fp", "upgrade", "--force", "-o", library,
                        library_path(SOURCE, "EasyEDA_Lib")], check=True, stdout=subprocess.DEVNULL)
        layout, = SOURCE.glob("*.kicad_pcb")
        text, positions, added = place_trial(layout.read_bytes(), library)
        folder = Path(temp) / "main_pcb"
        shutil.copytree(SOURCE, folder, ignore=shutil.ignore_patterns(
            "production", "*.lck", "*.kicad_prl", "*.pdf", "*-backups", "~*"))
        path = folder / layout.name
        path.write_text(text)
        board = pcbnew.LoadBoard(str(path))
        board.BuildListOfNets()
        if not pcbnew.ZONE_FILLER(board).Fill(board.Zones()):
            raise ValueError("zone refill failed")
        # Skip project settings. Otherwise pcbnew rewrites the netclass schema.
        if not pcbnew.SaveBoard(str(path), board, True):
            raise ValueError("could not save refilled board")
        path.write_text(merge_zones(text, path.read_text()))
        if path.with_suffix(".kicad_pro").read_bytes() != layout.with_suffix(".kicad_pro").read_bytes():
            raise ValueError("spacing trial changed project settings")
        netlist = Path(temp) / "main_pcb.xml"
        subprocess.run([cli, "sch", "export", "netlist", "--format", "kicadxml",
                        "-o", netlist, path.with_suffix(".kicad_sch")], check=True)
        reference = json.loads((REPO_ROOT / "verification/connectivity.json").read_text())
        if connectivity(netlist) != reference["main_pcb"]:
            raise ValueError("schematic connectivity changed")
        drc = output / "drc.json"
        subprocess.run([cli, "pcb", "drc", "--schematic-parity", "--all-track-errors",
                        "--format", "json", "-o", drc, path], check=True)
        result = json.loads(drc.read_text())
        counts = count_findings(result, "drc")
        if Path(result["source"]).name != layout.name or not result["kicad_version"].startswith("9."):
            raise ValueError("unexpected DRC source or version")
        report = dict(source_sha256=LAYOUT, kicad_version=result["kicad_version"],
                      original_vs_candidate=substrate_change(cli, layout, path, output),
                      offsets_mm=MOVES, positions_mm=positions, restored_courtyards=added,
                      changed_holes=["C12", "J53"], errors=counts["error"], warnings=counts["warning"],
                      findings=sorted([row["type"], item["description"]] for row in result["violations"]
                                      for item in row["items"]),
                      unconnected=len(result["unconnected_items"]), parity=len(result["schematic_parity"]))
        (output / "spacing.json").write_text(json.dumps(report, indent=2) + "\n")
        if counts["error"] or result["unconnected_items"] or result["schematic_parity"]:
            raise ValueError(f"review incomplete, inspect {drc}")
        (folder / "REVIEW_ONLY.md").write_text(
            "# Spacing trial only\n\nC12 and J53 holes moved. Check drill alignment, connector fit, "
            "trace entry and package margins before any release. See ../spacing.json.\n")
        path.with_suffix(".kicad_prl").unlink(missing_ok=True)
        folder.rename(output / "main_pcb")
        print(f"Spacing candidate in {output}, {counts['warning']} warnings. Review only.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", default="kicad-cli")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    generate(args.cli, args.output)
