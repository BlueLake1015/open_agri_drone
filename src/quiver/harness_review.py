"""Audit the local harness guide for conflicting references and repeated pin labels."""
from __future__ import annotations

import csv
from collections import Counter
import re
from xml.etree import ElementTree

from quiver.bom import REPO_ROOT

GUIDE = REPO_ROOT / "docs/Manufacturing/Harness-Manufacturing-Guide.mdx"
HEADINGS = re.compile(r"^## HAR-(\d+)(?: -> HAR-(\d+))?", re.M)


def sections(text):
    headings = list(HEADINGS.finditer(text))
    index = {}
    for i, heading in enumerate(headings):
        end = headings[i + 1].start() if i + 1 < len(headings) else len(text)
        ids = range(int(heading[1]), int(heading[2] or heading[1]) + 1)
        for key in ids:
            if key in index:
                raise ValueError(f"duplicate harness section {key}")
            index[key] = (ids, text[heading.start():end])
    return index


def tables(text):
    for match in re.finditer(r"(?:^\|[^\n]+(?:\n|$)){3,}", text, re.M):
        rows = [[s.strip().replace("*", "") for s in row.strip().strip("|").split("|")]
                for row in match[0].splitlines()]
        yield rows[0], rows[2:]


def refs(cells):
    result = set()
    for cell in cells:
        name = re.match(r"(Main|Bat|BC)[_ ]PCB\b", cell, re.I)
        if name:
            board = "main_pcb" if name[1].lower() == "main" else "battery_pcb"
            result.update((board, ref) for ref in re.findall(r"\b[JU]\d+\b", cell))
    return result


def pins(section):
    problems = []
    count = 0
    for header, rows in tables(section):
        if not (header[0].lower() == "wire id" and any("from" in s.lower() for s in header)):
            continue
        count += 1
        if len(header) != 5 or any(len(row) != 5 for row in rows):
            problems.append(f"table {count} column count")
            continue
        for column, side in [(2, "from"), (3, "to")]:
            values = [re.sub(r"^pin\s*", "", row[column], flags=re.I) for row in rows]
            for value, n in Counter(values).items():
                if value.isdigit() and n > 1:
                    problems.append(f"table {count} repeats {side} pin {value}")
    if not count:
        problems.append("no recognized pin table")
    return problems


def audit_harness(directory, bom):
    guide = GUIDE.read_text(encoding="utf-8")
    quick = {}
    for header, rows in tables(guide.split("## Tools Required")[0]):
        if header[:3] == ["Harness", "Source", "Destination"]:
            for row in rows:
                for key in re.findall(r"HAR-(\d+)", row[0]):
                    quick[int(key)] = refs(row[1:3])
    catalog = {name: {node.attrib["ref"] for node in ElementTree.parse(directory / f"{name}.xml")
                         .findall("./components/comp")} for name in ("battery_pcb", "main_pcb")}
    records = {GUIDE: sections(guide)}
    flagged = 0
    with (directory / "harness.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["id", "source", "destination", "reference_review", "section_review"])
        for item in bom.items():
            if item.sourcing != "harness":
                continue
            key = int(item.id.split("-")[1])
            path = REPO_ROOT / item.design_ref
            if path not in records:
                records[path] = sections(path.read_text(encoding="utf-8"))
            if key not in records[path] or key not in quick:
                raise ValueError(f"{item.id}: missing endpoint section or routing reference")
            ids, section = records[path][key]
            routes, = [rows for header, rows in tables(section) if header == ["FROM", "TO"]]
            if any(len(row) != 2 for row in routes):
                raise ValueError(f"{item.id}: expected two endpoint columns")
            notes = []
            all_refs = refs(cell for row in routes for cell in row)
            if all_refs != quick[key]:
                notes.append("routing summary differs")
            for board, ref in sorted(all_refs | quick[key]):
                if ref not in catalog[board]:
                    notes.append(f"{board} lacks {ref}")
            if len(ids) > 1:
                if len(routes) != len(ids):
                    raise ValueError(f"{item.id}: ambiguous shared routes")
                routes = [routes[key - ids.start]]
            issues = pins(section)
            flagged += int(bool(notes or issues))
            writer.writerow([item.id, " / ".join(a for a, _ in routes), " / ".join(b for _, b in routes),
                             ", ".join(notes) or ("references present" if all_refs else "external only"),
                             ", ".join(issues) or "manual pin verification needed"])
    return flagged
