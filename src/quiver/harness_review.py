"""Compare harness routing, pin tables and signal labels with KiCad XML exports."""
from __future__ import annotations

import csv
from collections import Counter
import re
from xml.etree import ElementTree

from quiver import terminal_review
from quiver.bom import REPO_ROOT
from quiver.endpoint_review import compare_endpoint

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
        if re.match(r"ATT_INT\b", cell):
            result.update(("attach_pcb", ref) for ref in re.findall(r"\bJ\d+\b", cell))
            continue
        name = re.match(r"(Main|Bat|BC)[_ ]PCB\b", cell, re.I)
        if name:
            board = "main_pcb" if name[1].lower() == "main" else "battery_pcb"
            result.update((board, ref) for ref in re.findall(r"\b[JU]\d+\b", cell))
    return result


def pin_tables(section):
    """Normalize both guide formats, retaining split contacts as one wire."""
    for header, rows in tables(section):
        if not any(cell.lower().startswith("from") for cell in header):
            continue
        if header[0].lower() == "cable color":
            rows = [[row[0], *row] for row in rows]
            header = ["Wire ID", *header]
        if header[0].lower() != "wire id":
            continue
        if len(header) != 5 or any(len(row) != 5 for row in rows):
            raise ValueError("unexpected pin table column count")
        yield header[2].partition(":")[2].strip(), rows


def numbers(cell):
    return re.split(r"\s+(?:and|&)\s+", re.sub(r"^pin\s*", "", cell, flags=re.I))


def pins(section):
    problems = []
    count = 0
    for count, (_, rows) in enumerate(pin_tables(section), 1):
        for column, side in [(0, "wire"), (2, "from"), (3, "to")]:
            values = [value for row in rows for value in numbers(row[column])]
            for value, n in Counter(values).items():
                if n > 1 and column == 0:
                    problems.append(f"table {count} repeats wire {value}")
                elif value.isdigit() and n > 1:
                    problems.append(f"table {count} repeats {side} pin {value}")
    if not count:
        problems.append("no recognized pin table")
    return problems


def signal_review(label, net):
    if not net:
        return "missing pin"
    if net.startswith("unconnected-"):
        return "marked unused" if label.upper() == "X" else "label differs"
    actual = net.removeprefix("/").removeprefix("+")
    if actual == label:
        return "same label"
    # Generic names omit the peripheral or channel. Keep them separate
    # from exact matches. Never infer polarity from connector orientation.
    if ((label in ("TX", "RX") and re.fullmatch(r"US?ART\d+_" + label + r"_TEL\d+", actual))
            or (label == "PWM" and re.fullmatch(r"IO_CH\d+", actual))):
        return "generic label"
    return "label differs"


def destination_review(label, net):
    # The guide uses unnumbered names for the links between the two PCBs.
    actual = net.removeprefix("/")
    if re.fullmatch(r"(CAN|I2C)\d+_(H|L|SDA|SCL)", actual):
        if re.sub(r"\d+(?=_)", "", actual, count=1) == label:
            return "generic label"
    return signal_review(label, net)


def compare_route(section, route, ids, key, nets):
    """Bind shared tables by source reference. Never infer external pin assignments."""
    source, destination = route
    source_refs = refs([source])
    dest_refs = refs([destination])
    if not source_refs:
        return
    board, = {name for name, _ in source_refs}
    ordered = re.findall(r"\b[JU]\d+\b", source)
    pinouts = list(pin_tables(section))
    if not pinouts:
        return
    if len(ordered) == 1 and len(pinouts) > 1:
        # Navigation tables appear in the reverse order of the routing summary.
        pinouts = [p for p in pinouts if p[0] == ordered[0]]
    if len(pinouts) != len(ordered):
        raise ValueError(f"HAR-{key:04}: ambiguous pin table assignment")
    for ref, (header, rows) in zip(ordered, pinouts):
        if re.fullmatch("[JU][0-9]+", header) and header != ref:
            raise ValueError(f"HAR-{key:04}: {header} differs from {ref}")
        for wire, _, start, end, label in rows:
            variants = label.split(" / ")
            if len(variants) > 1:
                if len(variants) != len(ids):
                    raise ValueError(f"HAR-{key:04}: ambiguous signal label")
                label = variants[key - ids.start]
            pin, = numbers(start)
            net = nets.get((board, ref, pin), "")
            for contact in numbers(end):
                result = signal_review(label, net)
                dest_net = ""
                dest_result = "external"
                if dest_refs:
                    target, = dest_refs
                    dest_net = nets.get((*target, contact), "")
                    dest_result = destination_review(label, dest_net)
                yield dict(id=f"HAR-{key:04}", wire=wire, board=board, ref=ref, pin=pin,
                           guide_signal=label, source_net=net, review=result, destination=destination,
                           contact=contact, destination_net=dest_net, destination_review=dest_result)


def stock_review(section):
    """Compare one harness template, without inferring the kit's quantity basis."""
    cut = [rows for header, rows in tables(section) if "Cut Length" in header]
    if not cut:
        return [None] * 4 + ["no cut table"]
    rows, = cut
    kit, = [r for _, data in tables(section) for r in data if r[0] == "Wire"]

    def mm(value):
        result = re.fullmatch(r"(\d+)\s*mm", value)
        if not result or int(result[1]) <= 0:
            raise ValueError(f"unrecognized wire length {value!r}")
        return int(result[1])

    if any(len(r) != 6 for r in rows) or len({r[0] for r in rows}) != len(rows):
        raise ValueError("invalid or duplicate cut row")
    lengths = [mm(r[3]) for r in rows]
    stock = mm(kit[-1])
    if stock < max(lengths):
        status = "below longest cut"
    elif stock < sum(lengths):
        status = "below sum, clarify quantity basis"
    else:
        status = "covers listed sum only"
    return [len(rows), max(lengths), sum(lengths), stock, status]


def audit_harness(directory, bom):
    guide = GUIDE.read_text(encoding="utf-8")
    quick = {}
    for header, rows in tables(guide.split("## Tools Required")[0]):
        if header[:3] == ["Harness", "Source", "Destination"]:
            for row in rows:
                for key in re.findall(r"HAR-(\d+)", row[0]):
                    quick[int(key)] = refs(row[1:3])
    catalog = {}
    nets = {}
    pin_rows = []
    stock = []
    terminals = []
    endpoints = []
    items = bom.by_id()
    for board in ("battery_pcb", "main_pcb", "attach_pcb"):
        xml = ElementTree.parse(directory / f"{board}.xml")
        catalog[board] = {node.attrib["ref"] for node in xml.findall("./components/comp")}
        if board == "main_pcb":
            headers = {n.attrib["ref"]: n.findtext("value") for n in xml.findall("./components/comp")}
        for net in xml.findall("./nets/net"):
            for node in net.findall("node"):
                nets[board, node.attrib["ref"], node.attrib["pin"]] = net.attrib["name"]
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
            stock.append([item.id, *stock_review(section)])
            terminals.extend(terminal_review.review(item.id, list(tables(section))))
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
            premade = (key == 28 and not all_refs and issues == ["no recognized pin table"]
                       and "Pre made cables with SMA connector" in section
                       and re.search(r'Termination &amp; Pinout Map">\s+N/A\s+</Step>', section))
            if premade:
                issues = []
            if "**Hold for review.**" in section:
                issues.append("guide hold")
            rows = []
            if all_refs:
                route, = routes
                rows = list(compare_route(section, route, ids, key, nets))
                if key in (12, 13, 14):
                    if refs([route[1]]) != {("attach_pcb", "J1")}:
                        issues.append("attachment connector reference differs")
                    if Counter(r["contact"] for r in rows) != Counter(map(str, range(1, 13))):
                        issues.append("incomplete or repeated attachment contacts")
                pin_rows.extend(rows)
                for field, side in (("review", "source"), ("destination_review", "destination")):
                    for issue, count in Counter(row[field] for row in rows).items():
                        if issue not in ("same label", "marked unused", "generic label", "external"):
                            issues.append(f"{side} {issue} ({count})")
            external, problems = compare_endpoint(key, rows, items, headers,
                                                  [header for header, _ in pin_tables(section)])
            endpoints.extend(external)
            issues.extend(problems)
            flagged += int(bool(notes or issues))
            pending = "premade SMA, verify cable" if premade else "manual pin verification needed"
            writer.writerow([item.id, " / ".join(a for a, _ in routes), " / ".join(b for _, b in routes),
                             ", ".join(notes) or ("references present" if all_refs else "external only"),
                             ", ".join(issues) or pending])
    with (directory / "harness-pins.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            "id", "wire", "board", "ref", "pin", "guide_signal", "source_net", "review",
            "destination", "contact", "destination_net", "destination_review"], lineterminator="\n")
        writer.writeheader()
        writer.writerows(pin_rows)
    with (directory / "endpoints.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["id", "ref", "pin", "source_net", "scope", "guide_contact",
                         "device_role", "comparison", "reference"])
        writer.writerows(endpoints)
    with (directory / "harness-stock.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["id", "cuts", "longest_mm", "sum_mm", "kit_mm", "review"])
        writer.writerows(stock)
    with (directory / "harness-terminals.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(terminal_review.FIELDS)
        writer.writerows(terminals)
    return flagged
