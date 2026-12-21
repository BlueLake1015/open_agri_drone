"""Cross-check schematic components and library courtyard coverage for review."""
from __future__ import annotations

import csv
from pathlib import Path
import re
import shutil
import subprocess
import json
from tempfile import TemporaryDirectory
import uuid
from xml.etree import ElementTree

from quiver.footprint_review import library_path


def components(netlist, archive):
    """Expand historical grouped designators and join by reference, preserving raw fields."""
    historical = {}
    if archive:
        with archive.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                refs = [ref.strip() for ref in row["Designator"].split(",")]
                if len(refs) != int(row["Quantity"]):
                    raise ValueError(f"{archive}: inconsistent quantity")
                for ref in refs:
                    if not ref or ref in historical:
                        raise ValueError(f"{archive}: duplicate or empty designator")
                    historical[ref] = row
    parts = ElementTree.parse(netlist).findall("./components/comp")
    schematic = {p.attrib["ref"]: p for p in parts}
    if not schematic or len(schematic) != len(parts):
        raise ValueError(f"{netlist}: empty or duplicate schematic entries")
    for ref in sorted(schematic.keys() | historical.keys()):
        part = schematic.get(ref)
        old = historical.get(ref, {})
        value = footprint = manufacturer = part_number = ""
        if part is not None:
            value = part.findtext("value", "")
            footprint = part.findtext("footprint", "")
            fields = {f.get("name"): f.text for f in part.findall("fields/field") if f.text}
            manufacturer = fields.get("Manufacturer") or fields.get("MFR", "")
            part_number = next((fields[k] for k in ("MPN", "Manufacturer Part", "Manufacturer_Part_Number")
                                if k in fields), "")
        status = []
        if not archive:
            status.append("no production BOM")
        elif part is None:
            status.append("archive only")
        elif not old:
            status.append("schematic only")
        else:
            if value != old["Value"]:
                status.append("value text")
            if footprint.split(":")[-1] != old["Footprint"]:
                status.append("footprint text")
        yield [netlist.stem, ref, value, footprint, manufacturer, part_number,
               old.get("Value", ""), old.get("Footprint", ""), ", ".join(status) or "same text"]


def write_inventory(directory, archives):
    with (directory / "components.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["board", "ref", "value", "footprint", "manufacturer", "mpn",
                         "archive_value", "archive_footprint", "comparison"])
        for board, archive in sorted(archives.items()):
            writer.writerows(components(directory / f"{board}.xml", archive))


def overlay(layout, library):
    """Add missing front-side rectangular courtyards to a disposable layout only."""
    added = []

    def process(match):
        source = match[0]
        if '.CrtYd"' in source:
            return source
        part = match[1]
        if Path(part).name != part or "\\" in part:
            raise ValueError("unexpected footprint name")
        ref = re.search(r'\(property "Reference" "([^"]+)"', source)[1]
        lib = (library / (part + ".kicad_mod")).read_text(encoding="utf-8")
        boxes = [block for block in re.findall(r'^\t\(fp_rect\n.*?^\t\)\n', lib, re.M | re.S)
                 if '(layer "F.CrtYd")' in block]
        if len(boxes) != 1 or '(layer "F.Cu")' not in source.split("(uuid", 1)[0]:
            raise ValueError(f"{ref}: unsupported courtyard projection")
        added.append(ref)
        block = re.sub(r'uuid "[^"]+"', f'uuid "{uuid.uuid4()}"', boxes[0])
        index = source.index("\t\t(pad ")
        return source[:index] + "".join("\t" + line for line in block.splitlines(True)) + source[index:]

    updated = re.sub(r'^\t\(footprint "EasyEDA_Lib:([^"]+)".*?^\t\)$', process, layout,
                     flags=re.M | re.S)
    return updated, sorted(added)


def project_courtyards(cli, project, directory):
    """Run an independent DRC with missing EasyEDA main-board courtyard rectangles."""
    with TemporaryDirectory() as work:
        root = Path(work)
        library = root / "export.pretty"
        archive = library_path(project.parent, "EasyEDA_Lib")
        if archive.is_dir():
            library = archive
        else:
            subprocess.run([cli, "fp", "upgrade", "--force", "-o", str(library), str(archive)],
                           check=True, stdout=subprocess.DEVNULL)
        layout = project.with_suffix(".kicad_pcb")
        text, added = overlay(layout.read_text(encoding="utf-8"), library)
        copy = root / "main_pcb"
        shutil.copytree(project.parent, copy, ignore=shutil.ignore_patterns("production", "*.lck"))
        (copy / layout.name).write_text(text, encoding="utf-8")
        path = root / "result.json"
        subprocess.run([cli, "pcb", "drc", "--format", "json", "--all-track-errors",
                        "-o", str(path), str(copy / layout.name)], check=True, stdout=subprocess.DEVNULL)
        report = json.loads(path.read_text(encoding="utf-8"))
        if "error" not in report["included_severities"] or Path(report["source"]).name != layout.name:
            raise ValueError("incomplete courtyard DRC")
        errors = [v for group in ("violations", "unconnected_items") for v in report[group]
                  if v["severity"] == "error"]
        data = {"source": layout.name, "added": added, "kicad_version": report["kicad_version"],
                "errors": [{"rule": row["type"], "items": sorted(i["description"] for i in row["items"])}
                           for row in errors]}
        (directory / "courtyards.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        return len(errors)
