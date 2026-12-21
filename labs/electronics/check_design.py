"""Check only the two passive teaching boards and optionally export fabrication files."""
from __future__ import annotations

import argparse
import csv
from pathlib import Path
import subprocess
import tempfile
from xml.etree import ElementTree
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
EXPECTED = {
    "ladder": {
        "T0": {"J1.1", "R1.1"},
        "T1": {"J1.2", "R1.2", "R2.2"},
        "T2": {"J1.3", "R2.1", "R3.1"},
        "T3": {"J1.4", "R3.2", "R4.2"},
        "T4": {"J1.5", "R4.1"},
    },
    "position": {"A": {"J1.1", "RV1.1"}, "W": {"J1.2", "RV1.2"}, "B": {"J1.3", "RV1.3"}},
}


def check_netlist(name: str, xml: Path) -> None:
    root = ElementTree.parse(xml)
    nets = {
        net.attrib["name"].lstrip("/"): {
            f"{node.attrib['ref']}.{node.attrib['pin']}" for node in net.findall("node")
        } for net in root.findall("nets/net")
    }
    if nets != EXPECTED[name]:
        raise ValueError(f"{name} probe connections differ from the lesson: {nets}")
    components = sorted((part.attrib["ref"], part.findtext("value"), part.findtext("footprint"))
                        for part in root.findall("components/comp"))
    with (ROOT / "bom.csv").open(newline="", encoding="utf-8") as stream:
        bom = sorted((row["reference"], row["value"], row["footprint"])
                     for row in csv.DictReader(stream) if row["board"] == name)
    if components != bom:
        raise ValueError(f"{name} references, values or footprints differ from bom.csv")


def check_board(cli: str, name: str, work: Path, export: bool) -> None:
    def run(*args):
        subprocess.run([cli, *args], check=True)

    source = ROOT / name / name
    if not source.with_suffix(".kicad_pro").is_file():
        raise ValueError(f"{name} project file missing, cannot verify local design rules")
    schematic = source.with_suffix(".kicad_sch")
    layout = source.with_suffix(".kicad_pcb")
    for kind, check, path, extra in [
        ("sch", "erc", schematic, []),
        ("pcb", "drc", layout, ["--schematic-parity"]),
    ]:
        run(kind, check, *extra, "--exit-code-violations", "--format", "json",
            "-o", work / f"{name}-{check}.json", path)
    xml = work / f"{name}.xml"
    run("sch", "export", "netlist", "--format", "kicadxml", "-o", xml, schematic)
    check_netlist(name, xml)
    print(f"{name} passed ERC, DRC, parity, netlist and BOM checks")
    if export:
        fab = work / name
        fab.mkdir()
        run("pcb", "export", "gerbers", "--no-protel-ext", "--layers", "F.Cu,B.Cu,F.Mask,B.Mask,F.Silkscreen,Edge.Cuts",
            "-o", fab, layout)
        run("pcb", "export", "drill", "--format", "excellon", "-o", fab, layout)
        layers = {"F_Cu", "B_Cu", "F_Mask", "B_Mask", "F_Silkscreen", "Edge_Cuts"}
        if {path.stem for path in fab.glob("*.gbr")} != {f"{name}-{layer}" for layer in layers}:
            raise ValueError(f"{name} needs all six Gerbers")
        drills = (fab / f"{name}.drl").read_text(encoding="ascii").splitlines()
        expected_holes = sum(len(pins) for pins in EXPECTED[name].values())
        if sum(line.startswith("X") for line in drills) != expected_holes:
            raise ValueError(f"{name} expected {expected_holes} drilled pads")
        with ZipFile(work / f"{name}-revA.zip", "w", compression=ZIP_DEFLATED) as archive:
            for file in sorted(fab.iterdir()):
                archive.write(file, file.name)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", default="kicad-cli", help="KiCad 9 executable")
    parser.add_argument("--out", type=Path, default=Path("build/bench-electronics"))
    parser.add_argument("--export", action="store_true", help="also save Gerbers and drills")
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=args.out) as temp:
        try:
            for name in EXPECTED:
                check_board(args.cli, name, Path(temp), args.export)
        except (OSError, ValueError, subprocess.CalledProcessError, ElementTree.ParseError) as exc:
            failed = Path(temp).with_name("failed-" + Path(temp).name)
            failed.mkdir()
            for report in Path(temp).iterdir():
                if report.suffix in {".xml", ".json"}:
                    report.replace(failed / report.name)
            parser.exit(1, f"Check failed for {name}. {exc}\nAvailable reports: {failed}\n")
        for file in Path(temp).iterdir():
            if file.is_file():
                file.replace(args.out / file.name)


if __name__ == "__main__":
    main()
