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


def footprint_review(footprint, historical):
    """Compare explicit package codes without equating different land patterns."""
    name = footprint.split(":")[-1]
    if not name or not historical:
        return "missing"
    if name == historical:
        return "same text"
    size = re.fullmatch(r"[CR]_(0805|0603)_\d{4}Metric_Pad[0-9.x]+mm_HandSolder", name)
    if size and size[1] == historical:
        return "same case code only"
    return "different"


def procurement(fields, archive_code):
    """Keep distinct manufacturer, distributor and historical namespaces."""
    data = {k: v.strip() for k, v in fields.items() if v and v.strip().casefold() not in ("", "n/a", "tbd", "~", "-")}
    maker = next((data[k] for k in ("Manufacturer", "Manufacturer_Name", "MFR",
                                    "MANUFACTURER", "MF") if k in data), "")
    key = next((k for k in ("MPN", "Manufacturer Part", "Manufacturer_Part_Number",
                            "MANUFACTURER_PART_NUMBER", "MP", "Part") if k in data), "")
    part = data.get(key, "")
    distributor = data.get("Supplier") or data.get("SUPPLIER", "")
    code = data.get("Supplier Part") or data.get("SUPPLIER PART NUMBER", "")
    if not code and "LCSC" in data:
        distributor, code = "LCSC", data["LCSC"]
    if not code and "Mouser Part Number" in data:
        distributor, code = "Mouser", data["Mouser Part Number"]
    status = "empty"
    if archive_code:
        if archive_code == part:
            status = "matches part text"
        elif archive_code == code:
            status = "matches supplier text"
        else:
            status = "unmatched"
    return [maker, part, key, distributor, code, archive_code, status]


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
        value = footprint = ""
        fields = {}
        if part is not None:
            value = part.findtext("value", "")
            footprint = part.findtext("footprint", "")
            fields = {f.get("name"): f.text for f in part.findall("fields/field") if f.text}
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
        yield [netlist.stem, ref, value, footprint, *procurement(fields, old.get("LCSC Part #", "")),
               old.get("Value", ""), old.get("Footprint", ""), ", ".join(status) or "same text",
               footprint_review(footprint, old.get("Footprint", ""))]


def resistor_values(netlist):
    """Compare explicit resistor values with retained Altium text on the same symbol."""
    xml = ElementTree.parse(netlist)
    nets = {(node.get("ref"), node.get("pin")): net.get("name")
            for net in xml.findall("./nets/net") for node in net.findall("node")}

    def nominal(text):
        # Only normalize k/K and a trailing ohm marker on integral values.
        return re.sub(r"^(\d+)R$", r"\1", text.strip().replace("k", "K"))

    for part in xml.findall("./components/comp"):
        ref = part.attrib["ref"]
        prior = part.findtext('fields/field[@name="ALTIUM_VALUE"]')
        if not prior or not re.fullmatch(r"R\d+", ref):
            continue
        value = part.findtext("value", "")
        yield [netlist.stem, ref, value, prior, part.findtext('fields/field[@name="MPN"]', ""),
               nets.get((ref, "1"), ""), nets.get((ref, "2"), ""),
               "same nominal text" if nominal(value) == nominal(prior) else "review"]


def write_inventory(directory, archives):
    with (directory / "components.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["board", "ref", "value", "footprint", "manufacturer", "mpn",
                         "mpn_field", "supplier", "supplier_code", "archive_lcsc", "archive_code_review",
                         "archive_value", "archive_footprint", "comparison", "footprint_review"])
        for board, archive in sorted(archives.items()):
            writer.writerows(components(directory / f"{board}.xml", archive))
    flagged = 0
    with (directory / "resistor-values.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["board", "ref", "value", "altium_value", "mpn", "pin1_net", "pin2_net", "comparison"])
        for board in sorted(archives):
            for row in resistor_values(directory / f"{board}.xml"):
                writer.writerow(row)
                flagged += int(row[-1] == "review")
    return flagged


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
        block = re.sub(r'uuid "[^"]+"', f'uuid "{uuid.uuid5(uuid.NAMESPACE_URL, "quiver:3310:courtyard:" + ref)}"', boxes[0])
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
