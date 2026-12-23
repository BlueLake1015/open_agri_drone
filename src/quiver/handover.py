"""Generate controlled handover records from the reviewed F9P baseline and check returned evidence."""

import argparse
import json
import re
from collections import Counter
from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from quiver import fit_budget
from quiver.bom import REPO_ROOT
from quiver.desk_build import BASE, REFERENCE, overlaps
from quiver.desk_records import DESK, fingerprint
from quiver.group_inventory import encoding, evaluate, trials
from quiver.inspection_review import review, write
from quiver.network_review import read
from quiver.review_package import read_run
from quiver.stack_study import ledger

DATA = DESK.parent
EVIDENCE = DATA / "handover"
DECISION = ("disposition", "reviewer", "evidence", "date", "expires")


def load(path):
    return json.loads(path.read_text())


def circuits():
    """One review record per alternative site, including the separately held resistor."""
    tiers = {r["mpn"]: r for r in read(REFERENCE / "candidates.csv")}
    checks = {(r["board"], r["ref"]): r for r in read(DATA / "circuits.csv")}
    for r in read(DATA / "sourcing.csv"):
        if r["status"] not in ("candidate", "hold"):
            continue
        row = checks.pop((r["board"], r["ref"]))
        if r["candidate_mpn"] != row["candidate_mpn"]:
            raise ValueError("unmatched alternative")
        tier = tiers.get(r["candidate_mpn"], {})
        yield {
            "board": r["board"],
            "ref": r["ref"],
            "status": r["status"],
            "original": r["source_mpn"],
            "candidate": r["candidate_mpn"],
            "manufacturer": r["candidate_maker"],
            "spec": r["catalog_spec"],
            "footprint": row["pad_review"],
            "circuit": row["scenario"],
            "pricing": tier.get("pricing", "held"),
            "source": r["reference"],
        }
    if checks:
        raise ValueError("incomplete circuit coverage")


def fasteners(items):
    samples = {r["code"]: r for r in read(REPO_ROOT / "bom/fastener-comparisons.csv")}
    for key, p in items.items():
        code = p["supplier_part_number"]
        if code not in samples:
            continue
        row = samples.pop(code)
        qty, pack = int(p["qty_order"]), int(row["pack"])
        count = (qty + pack - 1) // pack
        yield dict(
            id=key,
            item=p["name"],
            **row,
            order=qty,
            packs=count,
            excess=count * pack - qty,
            sample_total=Decimal(row["displayed_price"]) * count,
            review="check flange"
            if key == "FAST-005"
            else "check profile and kit"
            if key == "FAST-015"
            else "unqualified alternative",
        )
    if samples:
        raise ValueError("unmatched alternative supplier codes")


def drill_options():
    for r in read(DATA / "battery-drills.csv"):
        for finish in ("tin", "osp"):
            low, high = [
                Decimal(r[f"{finish}_finished_{end}_mm"]) for end in ("min", "max")
            ]
            for label in ("min_drill_mm", "reference_drill_mm"):
                drill = Decimal(r[label])
                yield {
                    "ref": r["ref"],
                    "holes": r["holes"],
                    "finish": finish,
                    "basis": label,
                    "drill_mm": drill,
                    "finished_min_mm": low,
                    "finished_max_mm": high,
                    "diametral_difference_min_mm": drill - high,
                    "diametral_difference_max_mm": drill - low,
                    "review": "geometric difference only, confirm tooling and finished limits",
                }


def cables():
    stock = {r["id"]: r for r in read(DATA / "harness-stock.csv")}
    pins = read(DATA / "harness-pins.csv")
    terminals = read(DATA / "harness-terminals.csv")
    for r in read(REFERENCE / "harnesses.csv"):
        key = r["id"]
        by_id = [p for p in pins if p["id"] == key]
        if len(by_id) != int(r["pin_rows"]):
            raise ValueError("changed pin table")
        ends = [t for t in terminals if t["id"] == key]
        spans = [
            set(range(int(v.split("-")[0]), int(v.split("-")[-1]) + 1))
            for t in ends
            if re.fullmatch(r"\d+(?:-\d+)?", v := t["published_awg"])
        ]
        common = "incomplete terminal data"
        if len(ends) >= 2 and len(spans) == len(ends):
            if key in {"HAR-0012", "HAR-0013"}:
                # The two tabulated Phoenix plugs are on the same side.
                # Include the 204523 peer terminal family from CLEARANCE.md.
                spans.append(set(range(26, 31)))
            common = " ".join(map(str, sorted(set.intersection(*spans)))) or "none"
            if key == "HAR-0014":
                common = "splice and peer review"
        s = stock.get(key, {})
        yield {
            "id": key,
            "rows": len(by_id),
            "shared_awg": common,
            "conflict": r["conflicts"],
            "gauge": r["gauge"],
            "repeated": r["repeated_source"],
            "kit_mm": s.get("kit_mm", ""),
            "cut_sum_mm": s.get("sum_mm", ""),
            "guide": r["original"],
            "review": "confirm both ends and stock basis",
        }


def hardware(items):
    special = {
        "FAST-014": "Head and flange versus trial envelope",
        "FAST-015": "Kit cases 0, 4 or 8 separate",
        "FAST-024": "Verify insert engagement and length",
        "FAST-036": "Verify stock unit and seal allowance",
    }
    for row in read(DATA / "detail-review/fastener-totals.csv"):
        key = row["id"]
        if row["bom_qty"] != items[key]["qty_vehicle"]:
            raise ValueError("fastener demand changed")
        yield dict(
            **row,
            code=items[key]["supplier_part_number"],
            review=special.get(key, "verify grade and kit"),
        )


def assembly(items):
    for r in read(DESK / "assembly-steps.csv"):
        ids = r["listed_ids"].split()
        active = [k for k in ids if k in items]
        unused = [k for k in ids if k not in items]
        if set(unused) - {"2333"}:
            raise ValueError("unmatched assembly part")
        yield {
            "step": r["step"],
            "title": r["title"],
            "selected": " ".join(active),
            "excluded": " ".join(unused),
            "hardware": r["hardware"],
            "check": r["check"],
        }


def main_board():
    candidate = load(REFERENCE / "candidate.json")
    warnings = {r["affected_items"].split()[-1] for r in read(DATA / "findings.csv")}
    source = read(DATA / "interface-study/separation.csv")
    for ref in sorted(warnings | candidate["offsets_mm"].keys()):
        dx, dy = candidate["offsets_mm"].get(ref, (0, 0))
        basis = next(
            (r["basis"] for r in source if r["ref"] == ref), "library geometry"
        )
        yield {
            "ref": ref,
            "source_warning": ref in warnings,
            "trial_dx_mm": dx,
            "trial_dy_mm": dy,
            "basis": basis,
            "check": "confirm original dimensions and placement before adoption",
        }


def rights():
    for r in read(DESK / "assets.csv"):
        yield {
            "asset": r["path"],
            "scope": r["scope"],
            "digest": r["sha256"],
            "review": r["review"],
        }
    for r in read(DESK / "packages.csv"):
        if r["evidence"] == "metadata only" or r["name"] == "cadquery-ocp":
            yield {
                "asset": r["name"],
                "scope": r["version"],
                "digest": r["metadata_sha256"],
                "review": "verify distribution and bundled native licenses",
            }


def forms(items):
    yield "features.csv", fit_budget.dimensions()
    yield "fit.csv", list(fit_budget.forms())
    yield "mass-ledger.csv", list(ledger(items, read(DESK / "units.csv")))
    for name, rows in [
        ("priorities", read(EVIDENCE / "priorities.csv")),
        ("hazards", read(EVIDENCE / "hazards.csv")),
        ("qualification", circuits()),
        ("assembly", assembly(items)),
        ("hardware", hardware(items)),
        ("pack-options", fasteners(items)),
        ("cables", cables()),
        ("drill-options", drill_options()),
        ("main-board", main_board()),
        ("rights", rights()),
        ("firmware", read(EVIDENCE / "firmware.csv")),
    ]:
        yield name + ".csv", [{**row, **dict.fromkeys(DECISION, "")} for row in rows]


def checked(expected, actual, as_of):
    for e, r in zip(expected, actual, strict=True):
        if r.keys() != e.keys() or any(
            v is None or (k not in DECISION and v != str(e[k])) for k, v in r.items()
        ):
            raise ValueError("changed review identity")
        if not any(r[k] for k in DECISION):
            yield "pending"
            continue
        if (
            r["disposition"] not in ("submitted", "blocked", "not applicable")
            or not r["reviewer"].strip()
            or not r["evidence"].strip()
        ):
            raise ValueError("missing evidence or unsupported disposition")
        when = date.fromisoformat(r["date"])
        expires = date.fromisoformat(r["expires"]) if r["expires"] else date.max
        if when > as_of or expires < when:
            raise ValueError("invalid review dates")
        yield "expired" if as_of > expires else r["disposition"]


def check():
    ids = [r["id"] for r in read(EVIDENCE / "priorities.csv")]
    if ids != [f"P{i}" for i in range(26, 74)]:
        raise ValueError("missing priority")
    for row in read(DESK / "assets.csv") + read(EVIDENCE / "inputs.csv"):
        if sha256((REPO_ROOT / row["path"]).read_bytes()).hexdigest() != row["sha256"]:
            raise ValueError("changed reference " + row["path"])
    files = list((REPO_ROOT / "src/pcb").glob("*/*.kicad_pcb"))
    if sorted(sha256(f.read_bytes()).hexdigest() for f in files) != sorted(
        r["layout_sha256"] for r in read(DATA / "board-proofs.csv")
    ):
        raise ValueError("changed layout")
    comparison = load(EVIDENCE / "comparison.json")
    pairs = overlaps(EVIDENCE, "margin-")
    if (
        pairs != {r["pair"]: r["after_mm3"] for r in comparison["pairs"]}
        or overlaps(REFERENCE)
        != {r["pair"]: r["before_mm3"] for r in comparison["pairs"]}
        or comparison["new"]
        or comparison["cleared"]
        or len(read(EVIDENCE / "margin-regions.csv")) != 23
    ):
        raise ValueError("changed margin trial")
    stock, trial = map(
        load(DATA / "firmware-build/linker.json").get, ("default", "readonly_trial")
    )
    if (
        stock["images"] != trial["images"]
        or stock["images"]["arducopter.bin"]
        != load(DATA / "firmware.json")["image_sha256"]
        or not stock["linker_rwx_warning"]
        or trial["linker_rwx_warning"]
    ):
        raise ValueError("changed linker evidence")
    groups = load(EVIDENCE / "groups.json")
    samples = groups["samples"]
    replay = load(EVIDENCE / "replay.json")
    digest = sha256(
        json.dumps(samples, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    if (
        replay["samples_sha256"] != [digest, digest]
        or replay["revision"] != groups["revision"]
        or replay["host_binary_sha256"][0] != groups["binary_sha256"]
    ):
        raise ValueError("simulator replay evidence changed")
    if (
        groups["selectors"] != trials()
        or groups["revision"] != load(DATA / "firmware.json")["reported_revision"]
        or evaluate(samples) != groups["observations"]
        or samples["combined"]["missing"]
        or [{k: str(v) for k, v in r.items()} for r in encoding(samples)]
        != read(EVIDENCE / "encoding.csv")
    ):
        raise ValueError("changed simulator evidence")
    if any(row["unknown"] or row["storage_flags"] for row in encoding(samples)):
        raise ValueError("unresolved parameter storage comparison")
    if len(overlaps(REFERENCE)) != 3 or len(list(circuits())) != 90:
        raise ValueError("review changed baseline")
    return "HOLD"


def materialize(run, destination, returned=None, as_of=None):
    if (
        read_run(run)[0] != "clearance-study"
        or (run / "profile.yaml").read_bytes() != (BASE / "profile.yaml").read_bytes()
        or (run / "mass/instances.csv").read_bytes()
        != (REFERENCE / "instances.csv").read_bytes()
    ):
        raise ValueError("use the clearance study")
    check()
    as_of = as_of or date.today()
    revision = fingerprint(run)
    key = {
        "revision": revision,
        "register_sha256": sha256(
            (EVIDENCE / "priorities.csv").read_bytes()
        ).hexdigest(),
    }
    if returned and load(returned / "handover.json") != key:
        raise ValueError("wrong return revision")
    destination.mkdir(parents=True, exist_ok=True)
    with (destination / "handover.json").open("x") as stream:
        stream.write(json.dumps(key, indent=2) + "\n")
    summary = {}
    for filename, expected in forms(read_run(run)[1]):
        if not returned:
            write(destination / filename, expected)
            continue
        actual = read(returned / filename)
        if filename == "features.csv":
            values = review(expected, actual, None)
            write(destination / "dimensions.csv", values)
            states = [v["finding"] for v in values]
        elif filename == "fit.csv":
            fits = list(fit_budget.evaluate(actual))
            write(destination / "fit.csv", fits)
            states = [v["finding"] for v in fits]
        elif filename == "mass-ledger.csv":
            if actual != expected:
                raise ValueError(
                    "mass ledger is reference only, submit documented mass forms"
                )
            continue
        else:
            states = list(checked(expected, actual, as_of))
        summary[filename] = Counter(states)
    if returned:
        counts = {
            "status": "HOLD",
            "as_of": as_of.isoformat(),
            **key,
            "results": summary,
        }
        (destination / "summary.json").write_text(json.dumps(counts, indent=2) + "\n")
    return summary


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--run", type=Path)
    cli.add_argument("--output", type=Path)
    cli.add_argument("--returned", type=Path)
    cli.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    opt = cli.parse_args()
    if not any((opt.run, opt.output, opt.returned)):
        print("Evidence consistent. Release", check())
    elif not opt.run or not opt.output or opt.output.exists():
        cli.error("specify --run and a new --output folder")
    else:
        print(materialize(opt.run, opt.output, opt.returned, opt.as_of))
