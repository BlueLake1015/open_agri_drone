"""Price comparisons and dated quote evaluation. No procurement authority."""
from datetime import date
from decimal import Decimal
from urllib.parse import urlparse
from quiver.bom import REPO_ROOT
from quiver.network_review import read


def amount(text):
    value = Decimal(text)
    if not value.is_finite() or value < 0:
        raise ValueError("invalid amount")
    return value


def quotes(items):
    for key, part in items.items():
        qty = part["qty_order"]
        if qty != "AR":
            qty = int(qty)
        if qty:
            yield dict(id=key,item=part["name"],demand=qty,expected_part=part["supplier_part_number"],
                       vendor="",part_number="",unit_usd="",min_qty="",pack_qty="",extra_usd="",
                       issued="",expires="",evidence="",reviewer="")


def evaluate(items, rows, as_of):
    """Only dated USD offers for exactly identified parts can enter a comparison."""
    catalog = {r["id"]:r for r in quotes(items)}
    offers = set()
    for r in rows:
        key = r["id"]
        ref = catalog[key]
        if (set(r) != set(ref) or any(v is None for v in r.values()) or
                any(str(r[f]) != str(ref[f]) for f in ("id","item","demand","expected_part"))):
            raise ValueError("quote identity changed")
        total = count = None
        flag = "missing evidence"
        if all(r[f].strip() for f in ("vendor","part_number","unit_usd","min_qty","pack_qty",
                                      "extra_usd","issued","expires","evidence","reviewer")):
            pair = key,r["vendor"].strip().casefold(),r["evidence"]
            if pair in offers:
                raise ValueError("duplicate offer")
            offers.add(pair)
            start, end = date.fromisoformat(r["issued"]),date.fromisoformat(r["expires"])
            step, minimum = int(r["pack_qty"]),int(r["min_qty"])
            unit, extras = amount(r["unit_usd"]),amount(r["extra_usd"])
            if end < start or min(step, minimum, unit) <= 0:
                raise ValueError("inconsistent quote")
            if not start <= as_of <= end:
                flag = "outside quote dates"
            elif ref["demand"] == "AR" or not ref["expected_part"] or ref["expected_part"] != r["part_number"]:
                flag = "manual specification review"
            else:
                count = ((max(minimum,ref["demand"])+step-1)//step)*step
                total = (unit*count+extras).quantize(Decimal("0.01"))
                flag = "comparison only"
        yield dict(id=key,vendor=r["vendor"],evidence=r["evidence"],status=flag,
                   quoted_qty=count,extended_usd=total)


def samples(items):
    seen = set()
    for r in read(REPO_ROOT/"bom/desk-suppliers.csv"):
        key, code = r["id"],r["manufacturer_part"]
        qty = int(items[key]["qty_order"])
        if (code != items[key]["supplier_part_number"] or key in seen or not code
                or code.replace("-","") not in urlparse(r["source"]).path.replace("-","").split("/")
                or amount(r["unit_usd"]) <= 0 or int(r["price_break"]) < 1):
            raise ValueError(f"{key}: supplied code or listing changed")
        seen.add(key)
        total = amount(r["unit_usd"])*qty if qty >= int(r["price_break"]) else None
        yield dict(**r,demand=qty,sample_usd=total,historical_usd=items[key]["order_cost_usd"],
                   status="comparison only" if total else "tier above demand")


def unpriced(items, prints):
    """Classify missing lines without double counting raw material and assembled kits."""
    polymers = {p["id"]:p for p in prints["prints"]}
    if len(polymers) != len(prints["prints"]):
        raise ValueError("duplicate print records")
    alternatives = {r["id"]:r["sample_usd"] for r in samples(items)}
    holds = {"FAST-014":"Head type and bearing area", "FAST-015":"Kit-supplied count and thread length",
             "FAST-024":"Insert type and length", "FAST-036":"Length, joint and stock unit"}
    for key,p in items.items():
        if p["qty_order"] == "0" or p["order_cost_usd"]:
            continue
        grams = None
        if key in polymers:
            row = polymers.pop(key)
            if int(p["qty_vehicle"]) != row["qty"]:
                raise ValueError("print quantity differs")
            grams = round(row["grids"][-1]["mass_g"]*row["qty"],3)
            ask = "Labor, support and reject cost. Exclude filament already in CONS-006"
        elif p["sourcing"]=="harness":
            ask = "Labor and test. Reconcile kit with HSUP before adding material"
        elif key.startswith("FAST-"):
            ask = holds.get(key, "Material, grade, pack size and availability")
        elif key in alternatives:
            ask = "Check alternate price, connector revision, termination and order quantity"
        else:
            ask = "Confirm specification, on-hand quantity and order unit"
        yield dict(id=key, item=p["name"], order_qty=p["qty_order"], supplier=p["supplier"],
                   part=p["supplier_part_number"], sample_usd=alternatives.get(key),
                   modeled_polymer_g=grams, evidence_needed=ask, reference=p["supplier_url"])
    if polymers:
        raise ValueError("unmatched print IDs")
