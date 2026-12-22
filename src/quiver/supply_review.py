"""Cross-check component samples, mechanical counts and both harness ends for desk review."""
import argparse
import json
from math import ceil
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse

from quiver.board_fit import write_csv
from quiver.bom import load_bom, REPO_ROOT
from quiver.fastener_review import declarations, GUIDE as ASSEMBLY
from quiver.harness_review import GUIDE, sections, tables
from quiver.network_review import read
from quiver.pcb_sourcing import candidate_totals

RECORDS = REPO_ROOT/"verification"


def samples(prices, catalog):
    result = {}
    for row in prices:
        key = row["mpn"]
        source = urlparse(row["source"])
        qty, unit, total = int(row["break_qty"]), Decimal(row["unit_price"]), Decimal(row["extended_price"])
        if (key in result or key not in catalog or source.scheme != "https"
                or (source.hostname, row["currency"]) not in {("www.digikey.com", "USD"),
                    ("www.mouser.com", "USD"), ("canada.newark.com", "Canadian site $")}
                or key not in source.path.replace("46437-9206", "464379206").split("/") or qty < 1 or not unit.is_finite()
                or not total.is_finite() or unit <= 0 or abs(unit*qty-total) > Decimal("0.005")):
            raise ValueError(f"{key}: ambiguous price tier")
        result[key] = row
    return result


def candidates():
    counts = {"attach_pcb": 3, "main_pcb": 1, "battery_pcb": 1, "fc_pcb": 1}
    totals = list(candidate_totals(read(RECORDS/"sourcing.csv"), counts))
    if [{k: str(v) for k, v in row.items()} for row in totals] != read(RECORDS/"candidate-totals.csv"):
        raise ValueError("candidate quantities changed")
    catalog = {r["mpn"]: r for r in read(REPO_ROOT/"bom/pcb-candidates.csv")}
    prices = samples(read(REPO_ROOT/"bom/pcb-price-samples.csv"), catalog)
    checks = defaultdict(list)
    for row in read(RECORDS/"circuits.csv"):
        if row["status"] == "candidate":
            checks[row["candidate_mpn"]].append(row)
    if checks.keys() != catalog.keys() or set(checks) != {r["candidate_mpn"] for r in totals}:
        raise ValueError("candidate inventory differs")
    for group in totals:
        key = group["candidate_mpn"]
        data = checks[key]
        refs = {f"{r['board']} {r['ref']} x{counts[r['board']]}" for r in data}
        if len(refs) != len(data) or refs != set(group["references"].split(", ")):
            raise ValueError("duplicate or mismatched candidate sites")
        price = prices.get(key, {})
        qty = int(price.get("break_qty", 0))
        pricing = ("missing" if not qty else "break exceeds demand" if qty > group["placements"]
                   else "sample only")
        yield dict(mpn=key, sites=len(data), installed=group["placements"],
                   pad_checks=" / ".join(sorted({r["pad_review"] for r in data})),
                   scenarios=" / ".join(sorted({r["scenario"] for r in data})),
                   break_qty=price.get("break_qty"), currency=price.get("currency"), unit_price=price.get("unit_price"),
                   source=price.get("source"), pricing=pricing, qualified="no")


def repeated_contacts(pins):
    """Distinguish a shared return from contradictory nets on the same numbered peer pin."""
    groups = defaultdict(list)
    for p in pins:
        if p["contact"].isdigit():
            groups[p["destination"], p["contact"]].append(p)
    for (peer, contact), rows in groups.items():
        nets = sorted({r["source_net"] for r in rows})
        if len(rows) > 1:
            yield f"{peer} {contact} receives " + " and ".join(nets)


def harnesses():
    source = sections(GUIDE.read_text())
    pins = read(RECORDS/"harness-pins.csv")
    gauges = read(RECORDS/"harness-terminals.csv")
    peers = read(RECORDS/"endpoints.csv")
    stock = {r["id"]: r for r in read(RECORDS/"harness-stock.csv")}
    routes = read(RECORDS/"harness.csv")
    if [r["id"] for r in routes] != [f"HAR-{i:04}" for i in range(1, 29)]:
        raise ValueError("unexpected harness inventory")
    for route in routes:
        key = route["id"]
        group = [r for r in pins if r["id"] == key]
        terminal = [r for r in gauges if r["id"] == key]
        wire = stock[key]
        start = Counter((r["ref"], r["pin"]) for r in group)
        shared = [f"{ref}.{pin} x{n}" for (ref, pin), n in start.items() if n > 1]
        issues = list(repeated_contacts(group))
        if "Unverified" in {r["contact"] for r in group}:
            issues.append("contact identity missing")
        if any(r["source_net"].startswith("unconnected-") and r["destination_net"] for r in group):
            issues.append("unused source to named peer rail")
        if key in ("HAR-0012", "HAR-0013", "HAR-0014"):
            block = source[int(key[-4:])][1]
            kit = {r[0]:r[1] for _, rows in tables(block) for r in rows if r[0].startswith("Connector ")}
            if (kit.get("Connector C") != "204523-1201" or {r["plug"] for r in terminal} != {"1704857","1704859"}
                    or len(start) != 10 or {r["contact"] for r in group} != set(map(str, range(1, 13)))):
                raise ValueError(f"{key}: changed harness pin or terminal inventory")
            common = set(range(26, 31))
            for r in terminal:
                low, high = map(int, r["published_awg"].split("-"))
                common.intersection_update(range(low, high+1))
            if not common:
                issues.append("no common direct wire gauge" if key != "HAR-0014"
                              else "separate splice and cable qualification needed")
        shortest = None
        if wire["longest_mm"] and wire["kit_mm"]:
            shortest = max(0, int(wire["longest_mm"])-int(wire["kit_mm"]))
        yield dict(id=key, pin_rows=len(group), distinct_source_contacts=len(start),
                   repeated_source=" | ".join(shared), conflicts=" | ".join(issues),
                   gauge=" | ".join(sorted({r["review"] for r in terminal})) or "unassessed",
                   peer=" | ".join(sorted({r["comparison"] for r in peers if r["id"] == key})) or "unassessed",
                   kit_below_longest_mm=shortest, stock=wire["review"], original=route["section_review"],
                   status="HOLD")


def stock_samples():
    """Keep supplier comparisons separate from order totals and check kit counts."""
    items = load_bom().by_id()
    masses = json.loads((RECORDS/"clearance-study/printing.json").read_text())
    plugs = Counter()
    for _, section in sections(GUIDE.read_text()).values():
        for _, rows in tables(section):
            for r in rows:
                if r[0].startswith("Connector ") and r[1].startswith("170485"):
                    plugs[r[1]] += int(r[3])
    for row in read(REPO_ROOT/"bom/stock-price-samples.csv"):
        key, listing = row["id"], row["listing"]
        unit = Decimal(row["unit_usd"])
        if not unit.is_finite() or unit <= 0:
            raise ValueError("invalid indexed amount")
        if key == "PETG-CF":
            if row["quantity"] != "1000" or any(items[p["id"]].material != key for p in masses["prints"]):
                raise ValueError("unexpected material or roll")
            amount = ceil(masses["subtotal_g"]/1000)
            basis = "kg rolls in print scenario, excludes waste, labor and hardware"
            guide = None
        else:
            if items[key].suppliers[0].part_number != listing or row["quantity"] != "1":
                raise ValueError("plug identity or unit changed")
            amount, guide = items[key].qty, plugs.pop(listing, 0)
            basis = "BOM count, compare guide kit rows only"
        yield dict(id=key, listing=listing, basis=basis, sample_qty=amount, kit_count=guide,
                   bom_minus_kit=amount-guide if guide is not None else None,
                   sample_total_usd=unit*amount, source=row["source"])
    if plugs:
        raise ValueError("unrecognized PTSM plug")


def fasteners():
    lines = list(declarations(ASSEMBLY.read_text()))
    items = load_bom().by_id()
    line, = [r for r in lines if r["id"] == "FAST-015"]
    sites = read(RECORDS/"interface-study/step12.csv")
    if (Counter(r["group"] for r in sites) != {"controller pattern": 4, "switch posts": 4}
            or line["explicit_uses"] != len(sites) or items["FAST-015"].qty != line["listed_qty"]):
        raise ValueError("reconcile changed Step 12 inventory")
    for switches in (0, 4):
        for carrier in (0, 4):
            demand = len(sites)-switches-carrier
            yield dict(id="FAST-015", switch_kit_assumed=switches, controller_kit_assumed=carrier,
                       distinct_sites=len(sites), separate_demand=demand, bom=items["FAST-015"].qty,
                       demand_minus_bom=demand-items["FAST-015"].qty, status="verify supplied hardware")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    for name, function in (("stock", stock_samples), ("fasteners", fasteners), ("candidates", candidates), ("harnesses", harnesses)):
        rows = list(function())
        write_csv(args.output/f"{name}.csv", rows)
        print(name, len(rows))
