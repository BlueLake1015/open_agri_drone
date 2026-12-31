"""Cross-check selected purchase records against actual PCB pads and schematic nets."""
import csv
import re
from itertools import combinations
from xml.etree import ElementTree

from quiver.review.harness import refs

from quiver.review.sourcing import PASSIVES


def read_pads(layout):
    """KiCad 9 local footprint coordinates. Keep repeated electrical numbers distinct."""
    result = {}
    for block in re.findall(r'^\t\(footprint .*?^\t\)$', layout, re.M | re.S):
        ref, = re.findall(r'\(property "Reference" "([^"]+)"', block)
        if ref in result:
            raise ValueError(f"{ref}: duplicate footprint")
        pads = re.findall(r'^\t\t\(pad .*?^\t\t\)$', block, re.M | re.S)
        result[ref] = block.split('"')[1], pads
    return result


def pad_check(row, footprint, pads):
    if footprint != row["footprint"]:
        return "footprint differs"
    code = PASSIVES.get(footprint)
    if not code:
        return "special footprint, review separately"
    x, width, height = {"C": ("1.0375", "1.175", "1.45"), "R": ("1", "1.2", "1.4")}[code]
    if len(pads) != 2:
        return "pad count differs"
    for i, pad in enumerate(sorted(pads), 1):
        if (f'(pad "{i}" smd roundrect' not in pad or f"(size {width} {height})" not in pad
                or not re.search(r"\(at " + ("-" if i == 1 else "") + re.escape(x) + r" 0[ )]", pad)):
            return "pad geometry differs"
    return "0805 local size and spacing match"


def rail(name):
    """Nominal labels only. Do not assign voltages to switched, HV or unknown nets."""
    if name in {"+3V3", "/IO_VDD_3V3", "/VDD_3V3_SPEKTRUM"}:
        return 3.3
    if name in {"+5V", "VDD5V_BRICK2"} or name.startswith(("/VDD_5V_", "/VDD5V_BRICK")):
        return 5
    if name == "+12V":
        return 12
    return None


def screen(row, nets):
    """Report arithmetic scenarios only. Leave unknown operating conditions blank."""
    if row["status"] == "hold":
        return "source conflict", None, None
    if len(nets) != 2:
        return "connector", None, None
    if row["value"] == "0R":
        return "possible net tie if fitted", None, None
    for name, peer in (nets, nets[::-1]):
        volts = rail(name)
        if not volts:
            continue
        if row["ref"].startswith("C") and peer == "GND":
            rating = re.search(r" (\d+) V ", row["catalog_spec"])
            if rating:
                return "nominal voltage / catalogue rating", volts, volts / int(rating[1])
        if (re.fullmatch(r"Net-\(LED\d+-A\)", peer)
                and row["catalog_spec"] == "1% 0.125 W" and row["ref"].startswith("R")):
            value = row["value"].upper()
            if re.fullmatch(r"\d+(K\d*|R)?", value):
                resistance = float(value.replace("K", ".").rstrip("R")) * (1000 if "K" in value else 1)
                # Hypothetical grounded anode, minimum resistance at 1% tolerance.
                return "grounded LED anode W / catalogue W", volts, volts**2 / (0.99 * resistance * 0.125)
    return "operating conditions needed", None, None


def parallel_links(pins, ties):
    """Identify two distinct conductors spanned by nominal shorts at both ends."""
    for a, b in combinations(pins, 2):
        if (a["id"] != b["id"] or a["board"] != b["board"] or a["destination"] != b["destination"]
                or not a["destination_net"] or not b["destination_net"]):
            continue
        target, = refs([a["destination"]])
        src = ties.get((a["board"], frozenset((a["source_net"], b["source_net"]))))
        dst = ties.get((target[0], frozenset((a["destination_net"], b["destination_net"]))))
        if src and dst:
            yield [a["id"], a["wire"], b["wire"], a["board"], src, target[0], dst,
                   "both conductors tied if both zero-ohm parts fitted"]


def audit(directory, layouts):
    with (directory / "sourcing.csv").open(newline="", encoding="utf-8") as stream:
        all_parts = list(csv.DictReader(stream))
    requests = [r for r in all_parts if r["status"] in {"candidate", "hold"}]
    ties = {}
    rows = []
    issues = 0
    for board, path in sorted(layouts.items()):
        parts = read_pads(path.read_text())
        xml = ElementTree.parse(directory / f"{board}.xml")
        pins = {}
        for net in xml.findall("./nets/net"):
            for node in net.findall("node"):
                pins.setdefault(node.get("ref"), {})[node.get("pin")] = net.get("name")
        for part in all_parts:
            if part["board"] == board and part["value"] == "0R":
                nets = frozenset(pins.get(part["ref"], {}).values())
                if len(nets) == 2:
                    ties[board, nets] = part["ref"]
        for r in requests:
            if r["board"] != board:
                continue
            ref = r["ref"]
            footprint, pads = parts.get(ref, ("", []))
            check = pad_check(r, footprint, pads)
            ordered = sorted(pins.get(ref, {}).items())
            nets = [name for _, name in ordered]
            if not nets or (r["footprint"] in PASSIVES and [n for n, _ in ordered] != ["1", "2"]):
                check = "pin inventory differs"
            kind, volts, ratio = screen(r, nets)
            issues += int(check.endswith("differs") or (ratio is not None and ratio >= 1))
            rows.append([board, ref, r["status"], r["candidate_mpn"], len(pads), check,
                         " | ".join(f"{n}={v}" for n, v in ordered), kind, volts,
                         None if ratio is None else round(ratio, 6)])
    if len(rows) != len(requests):
        raise ValueError("incomplete circuit review")
    with (directory / "circuits.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["board", "ref", "status", "candidate_mpn", "pad_count", "pad_review",
                         "schematic_pins", "scenario", "nominal_v", "ratio"])
        writer.writerows(rows)
    with (directory / "harness-pins.csv").open(newline="", encoding="utf-8") as stream:
        links = list(parallel_links(list(csv.DictReader(stream)), ties))
    with (directory / "harness-ties.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["id", "wire_a", "wire_b", "source", "source_link", "destination",
                         "destination_link", "review"])
        writer.writerows(links)
    return issues, len(links)
