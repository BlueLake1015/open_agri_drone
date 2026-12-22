"""Generate isolated KiCad inspection sets for the four recorded layouts, never a release."""
from __future__ import annotations

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from quiver.bom import REPO_ROOT, load_bom
from quiver.board_proofs import generate as proofs
from quiver.variant import compatibility


def check_plots(directory, count):
    job, = directory.glob("*.gbrjob")
    data = json.loads(job.read_text())
    if data["GeneralSpecs"]["LayerNumber"] != count:
        raise ValueError("copper layer count differs")
    expected = {"Profile,NP", "Copper,L1,Top", f"Copper,L{count},Bot"}
    expected.update(f"Copper,L{i},Inr" for i in range(2, count))
    expected.update(f"{kind},{side}" for side in ("Top", "Bot") for kind in ("Legend", "Soldermask", "Paste"))
    paths = {p.name for p in directory.glob("*.gbr")}
    for entry in data["FilesAttributes"]:
        path, function = entry["Path"], entry["FileFunction"]
        # KiCad 9 job metadata and X2 use different names for these functions.
        function = "Profile,NP" if function == "Profile" else function.replace(
            "SolderPaste,", "Paste,").replace("SolderMask,", "Soldermask,")
        if path not in paths or function not in expected:
            raise ValueError(f"{path}: missing or duplicate plot or function")
        paths.remove(path)
        expected.remove(function)
        plot = (directory / path).read_text()
        if (f"%TF.FileFunction,{function}*%" not in plot or "%MOMM*%" not in plot
                or "%TF.SameCoordinates,Original*%" not in plot or not plot.rstrip().endswith("M02*")):
            raise ValueError(f"{path}: check axes, units, layer and terminator")
        if function.startswith(("Copper,", "Profile,")) and not re.search(r"D0[13]\*", plot):
            raise ValueError(f"{path}: no draws or flashes")
    if paths or expected:
        raise ValueError(f"unlisted or missing plots {paths} {expected}")
    return len(data["FilesAttributes"])


def check_drill(text, kind, layers):
    header = "Plated" if kind == "PTH" else "NonPlated"
    if (f"TF.FileFunction,{header},1,{layers},{kind}" not in text or "\nMETRIC\n" not in text
            or "\nG90\n" not in text or not text.rstrip().endswith("M30")):
        raise ValueError("unexpected drill class, units, mode or end marker")
    # Each coordinate-only line is a hit. G85 and routed slots are counted
    # once at their start rather than as two unrelated circular holes.
    hits = 0
    tools = set()
    tool = None
    for line in text.splitlines():
        if re.fullmatch(r"T\d+C[\d.]+", line):
            tools.add(line.split("C")[0])
        elif re.fullmatch(r"T\d+", line):
            tool = line
        elif line.startswith(("X", "G00X")):
            if tool not in tools or not re.fullmatch(r"(?:G00)?X-?[\d.]+Y-?[\d.]+(?:G85X-?[\d.]+Y-?[\d.]+)?", line):
                raise ValueError(f"unknown drill tool or hit {line}")
            hits += 1
    return hits


def generate(cli, output):
    proofs(cli, output)
    inventory = load_bom().by_id()
    (output / "HOLD.txt").write_text(
        "ENGINEERING REVIEW ONLY. No orders or production use.\n"
        "Open issues include J9/J10, R8, main board spacing and population.\n"
        "The exports use the current layouts, not the experimental spacing copy.\n")
    with (output / "proofs.csv").open(newline="") as stream:
        counts = {r["id"]: r for r in csv.DictReader(stream)}
    if set(counts) != {"3310", "3320", "3330", "3331"}:
        raise ValueError("unexpected board inventory")
    records = []
    for key, meta in compatibility()["board_models"].items():
        source = REPO_ROOT / inventory[key].design_ref / meta["layout"]
        directory = output / key / "HOLD"
        directory.mkdir()
        copper = re.findall(r'^\s*\(\d+ "((?:F|B|In\d+)\.Cu)" ', source.read_text(), re.M)
        layers = copper + [f"{side}.{kind}" for side in "FB" for kind in ("Mask", "SilkS", "Paste")] + ["Edge.Cuts"]
        for cmd in (["gerbers", "--no-protel-ext", "--layers", ",".join(layers)],
                    ["drill", "--excellon-separate-th"]):
            subprocess.run([cli, "pcb", "export", *cmd, "-o", str(directory)+"/", source],
                           check=True, stdout=subprocess.DEVNULL)
        plots = check_plots(directory, len(copper))
        readings = {}
        for tag, field in (("PTH", "plated"), ("NPTH", "unplated")):
            path, = directory.glob(f"*-{tag}.drl")
            hits = check_drill(path.read_text(), tag, len(copper))
            if hits != int(counts[key][field]):
                raise ValueError(f"{key} {tag}: {hits} commands differ from {counts[key][field]} report entries")
            readings[field] = hits
        if sha256(source.read_bytes()).hexdigest() != meta["layout_sha256"]:
            raise ValueError("layout changed during export")
        records.append(dict(id=key, copper=len(copper), plots=plots, **readings, status="HOLD",
                            positions=int(counts[key]["positions"]), layout_sha256=meta["layout_sha256"]))
        print(records[-1], flush=True)
    (output / "inspection.json").write_text(json.dumps(records, indent=2)+"\n")
    files = sorted(p for p in output.rglob("*") if p.is_file())
    (output / "SHA256SUMS").write_text("".join(
        f"{sha256(p.read_bytes()).hexdigest()}  {p.relative_to(output).as_posix()}\n" for p in files))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", default="kicad-cli")
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    generate(options.cli, options.output)
