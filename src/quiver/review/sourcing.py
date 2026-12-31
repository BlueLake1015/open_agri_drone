"""Review purchase candidates and battery connector drills without editing PCB sources."""
from collections import Counter
import csv
from decimal import Decimal
from math import hypot
import re

from quiver.bom import REPO_ROOT

CATALOG = REPO_ROOT / "bom/pcb-candidates.csv"
# Keys are limited to the exact land patterns examined in this revision.
PASSIVES = {
    "Resistor_SMD:R_0805_2012Metric_Pad1.20x1.40mm_HandSolder": "R",
    "Capacitor_SMD:C_0805_2012Metric_Pad1.18x1.45mm_HandSolder": "C",
}
SPECIAL = {
    ("Snapeda:CONN12_2077601281_MOL", "2077601281"): "J",
    ("Snapeda:CONN_SD-46437-9000_06_MOL", "464379206"): "J",
    ("Snapeda:RES_PWR163_BRN", "PWR163S-25-33R0F"): "R",
}


def lookup_key(row):
    footprint, value = row["footprint"], row["value"]
    kind = SPECIAL.get((footprint, value)) or PASSIVES.get(footprint)
    if not kind or not re.fullmatch(kind + r"\d+", row["ref"]):
        return None
    # Retain voltage and package restrictions. Only these exact aliases were reviewed.
    if kind == "C":
        value = {"100nf": "100nF", "1uf": "1uF", "10uF, 10V, 0805": "10uF"}.get(value, value)
    elif kind == "R":
        value = value.replace("k", "K")
        if value == "330":
            value = "330R"
    return kind, value


def feature(row):
    ref, fp = row["ref"], row["footprint"].split(":")[-1]
    if re.fullmatch(r"JP\d+", ref) and fp.startswith("SolderJumper-"):
        return "solder jumper"
    if re.fullmatch(r"TP\d+", ref) and fp.startswith("TestPoint_Pad_"):
        return "test pad"
    if row["board"] == "attach_pcb" and fp == "C2826546-BWCD-L4.5W2.0H2.3_only_Pad_D2.0mm_1":
        return "contact pad"
    return ""


def sourcing(rows, catalog):
    """Preserve raw MPN fields and make conflicts visible even when the archive agrees."""
    candidates = {(r["kind"], r["value"]): r for r in catalog}
    if not candidates or len(candidates) != len(catalog):
        raise ValueError("empty or duplicate candidate keys")
    codes = {r["mpn"]: key for key, r in candidates.items()}
    if len(codes) != len(candidates) or "" in codes:
        raise ValueError("duplicate or empty candidate part number")
    for row in rows:
        number = row["mpn"]
        key = lookup_key(row)
        part = candidates.get(key, {})
        problem = feature(row)
        if problem:
            status = "board feature"
            part = {}
        elif row["comparison"] == "archive only":
            status, problem, part = "hold", "missing schematic reference", {}
        elif number and number in codes and codes[number] != key:
            status, problem = "hold", "catalog value or package conflicts with source MPN"
        elif not number and part:
            status = "candidate"
            if key[1] == "PWR163S-25-33R0F":
                problem = "verify power rating and thermal design"
            elif key[1] == "464379206":
                problem = "verify termination and plated hole size"
            else:
                problem = "verify requirements and land pattern"
        elif not number:
            status, problem = "unresolved", "no reviewed candidate"
        else:
            status = "source field"
            part = {}
        yield dict(board=row["board"], ref=row["ref"], value=row["value"], footprint=row["footprint"],
                   source_mpn=number, status=status, review=problem,
                   candidate_maker=part.get("manufacturer", ""), candidate_mpn=part.get("mpn", ""),
                   catalog_spec=part.get("catalog_spec", ""), reference=part.get("source", ""))


def pattern_error(points):
    """Match ten holes per contact in the footprint frame, ignoring translation only."""
    # SD-46437-9000. Each circuit has two columns, each with five holes.
    pattern = {(f"P{i + 1}", i * 5.5 + column * 3, row * 2.5)
               for i in range(6) for column in range(2) for row in range(5)}
    if len(points) != len(pattern):
        return None
    x0 = min(p[1] for p in points)
    y0 = min(p[2] for p in points)
    distances = []
    for pin, x, y in points:
        options = [(hypot(x - x0 - px, y - y0 - py), (name, px, py))
                   for name, px, py in pattern if name == pin]
        if not options:
            return None
        error, target = min(options)
        distances.append(error)
        pattern.remove(target)
    return max(distances)


def connector_pads(layout):
    """Read both reviewed Molex footprints in the KiCad 9 layout."""
    found = set()
    for block in re.findall(r'^\t\(footprint .*?^\t\)$', layout, re.M | re.S):
        if not block.startswith('\t(footprint "Snapeda:CONN_SD-46437-9000_06_MOL"'):
            continue
        ref, = re.findall(r'\(property "Reference" "([^"]+)"', block)
        if ref in found or '(property "Value" "464379206"' not in block:
            raise ValueError(f"{ref}: unexpected battery connector revision")
        found.add(ref)
        pads = re.findall(r'^\t\t\(pad .*?^\t\t\)$', block, re.M | re.S)
        diameters = []
        points = []
        for pad in pads:
            if "(drill " not in pad:
                continue
            pin, = re.findall(r'\(pad "(P[1-6])" thru_hole circle', pad)
            drill, = re.findall(r'\(drill ([0-9.]+)\)', pad)
            x_y, = re.findall(r'\(at ([-0-9.]+) ([-0-9.]+)(?: [-0-9.]+)?\)', pad)
            points.append((pin, *map(float, x_y)))
            diameters.append(Decimal(drill))
        if not diameters or len(diameters) != block.count("(drill "):
            raise ValueError(f"{ref}: incomplete drill extraction")
        yield ref, block, points, diameters
    if found != {"J9", "J10"}:
        raise ValueError("expected battery connectors J9 and J10")


def battery_drills(layout):
    """Keep KiCad drill entries separate from the finish-specific PS-46436-100 ranges."""
    for ref, _, points, diameters in connector_pads(layout):
        tin = sum(not Decimal("0.97") <= d <= Decimal("1.07") for d in diameters)
        osp = sum(not Decimal("0.99") <= d <= Decimal("1.09") for d in diameters)
        delta = pattern_error(points)
        yield dict(ref=ref, mpn="464379206", holes=len(diameters),
                   ten_per_contact=delta is not None,
                   max_grid_error_mm=round(delta, 8) if delta is not None else "",
                   nominal_grid_match=delta is not None and delta <= 0.0001,
                   min_drill_mm=min(diameters), max_drill_mm=max(diameters),
                   reference_drill_mm="1.15", tin_finished_min_mm="0.97", tin_finished_max_mm="1.07",
                   nominal_outside_tin=tin, osp_finished_min_mm="0.99", osp_finished_max_mm="1.09",
                   nominal_outside_osp=osp, review="confirm finish, finished holes and termination")


def candidate_totals(reviews, board_counts):
    """Count only candidate placements on fitted boards, excluding holds and spare PCBs."""
    groups = {}
    for row in reviews:
        if row["status"] != "candidate":
            continue
        board = row["board"]
        count = board_counts[board]
        if type(count) is not int or count < 1:
            raise ValueError(f"{board}: expected a positive installed quantity")
        mpn = row["candidate_mpn"]
        group = groups.setdefault(mpn, dict(manufacturer=row["candidate_maker"], candidate_mpn=mpn,
                                           catalog_spec=row["catalog_spec"], placements=0, references=[],
                                           reference=row["reference"]))
        group["placements"] += count
        group["references"].append(f"{board} {row['ref']} x{count}")
    for mpn, group in sorted(groups.items()):
        yield group | {"references": ", ".join(group["references"])}


def write_sourcing(directory, battery, board_counts):
    with CATALOG.open(newline="", encoding="utf-8") as stream:
        catalog = list(csv.DictReader(stream))
    with (directory / "components.csv").open(newline="", encoding="utf-8") as stream:
        reviews = list(sourcing(csv.DictReader(stream), catalog))
    drills = sorted(battery_drills(battery.read_text(encoding="utf-8")), key=lambda r: r["ref"])
    totals = list(candidate_totals(reviews, board_counts))
    for name, rows in [("sourcing", reviews), ("battery-drills", drills), ("candidate-totals", totals)]:
        with (directory / f"{name}.csv").open("w", newline="", encoding="utf-8") as stream:
            columns = list(rows[0]) if rows else [
                "manufacturer", "candidate_mpn", "catalog_spec", "placements", "references", "reference"]
            writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    return (Counter(r["status"] for r in reviews),
            sum(bool(r["nominal_outside_tin"] or r["nominal_outside_osp"] or not r["nominal_grid_match"]) for r in drills))
