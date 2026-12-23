"""Audit the follow-up digital review, produce records and link returned evidence."""

import argparse
import base64
import json
import re
from datetime import date
from hashlib import sha256
from importlib.metadata import distribution
from pathlib import Path

from quiver.archive_sim import compare, scenarios
from quiver.assembly_checks import budgets
from quiver.desk_records import DESK, assess
from quiver.handover import DECISION, checked, load
from quiver.inspection_review import write
from quiver.network_review import read

FOLDER = DESK.parent / "offline"


def libraries():
    """Fingerprint installed Linux CAD shared objects against the distribution's RECORD."""
    for row in read(DESK / "packages.csv"):
        if row["environment"] != "CAD and dev":
            continue
        dist = distribution(row["name"])
        if dist.version != row["version"]:
            raise ValueError(f"{dist.name} version drift")
        for p in sorted(dist.files or [], key=str):
            if not re.search(r"\.so(?:\.\d+)*$", p.name):
                continue
            h = sha256(p.read_binary())
            if (
                not p.hash
                or p.hash.mode != "sha256"
                or base64.urlsafe_b64encode(h.digest()).decode().rstrip("=")
                != p.hash.value
            ):
                raise ValueError(f"{p} differs from installed RECORD")
            yield {
                "name": dist.name,
                "version": dist.version,
                "path": str(p),
                "sha256": h.hexdigest(),
                "notice": row["declared"],
                "status": "native dependency rights review",
            }


def insert_screen():
    """Only geometric candidates. Retain every ambiguous 4 mm segment."""
    for r in read(DESK / "bores.csv"):
        if (
            r["part"] not in ("2311", "2312", "2313", "2321", "2411", "2412")
            or float(r["diameter_mm"]) != 4
        ):
            continue
        short = r["part"] == "2311"
        installed = 3.8 if short else 5.7
        residual = round(float(r["depth_mm"]) - installed, 6)
        yield {
            "part": r["part"],
            "feature": r["feature"],
            "candidate": "FAST-024" if short else "FAST-021",
            "installed_mm": installed,
            "straight_mm": r["depth_mm"],
            "delta_mm": residual,
            "review": "shorter than installed length"
            if residual < 0
            else "check actual seat and process",
        }


def application_fields():
    fields = [
        ("APP-01", "Country, regional authority and site"),
        ("APP-01", "Responsible operator and organization"),
        ("APP-02", "Equipment model and revision"),
        ("APP-02", "Product identity, label revision and proposed use"),
        ("APP-03", "Equipment maker interface compatibility statement"),
        ("APP-04", "Installed load review"),
        ("APP-05", "Electrical compatibility and fault evidence"),
        ("APP-06", "Material declarations, cleaning compatibility and exposure"),
        ("APP-07", "Independent containment and loss-of-control review"),
        ("APP-08", "Site exposure restrictions"),
        ("APP-09", "Approved service policy and review intervals"),
        ("APP-10", "Local decisions and authorization scope"),
        ("APP-15", "Independent acceptance criteria and anomaly closure"),
    ]
    for key, label in fields:
        yield dict(question=key, field=label, value="", **dict.fromkeys(DECISION, ""))


def crosscheck(folder, as_of):
    identity = load(folder / "offline.json")
    if (
        identity["revision"] != load(folder / "revision.json")["revision"]
        or identity["revision"] != load(folder / "handover.json")["revision"]
        or identity["queue"] != sha256((FOLDER / "queue.csv").read_bytes()).hexdigest()
    ):
        raise ValueError("configuration or review revision changed")
    app = {r["id"]: r["state"] for r in assess(read(folder / "application.csv"), as_of)}
    expected = [
        dict(**r, **dict.fromkeys(DECISION, ""))
        for r in read(DESK.parent / "handover/hazards.csv")
    ]
    actual = read(folder / "hazards.csv")
    hazard = {
        r["id"]: s
        for r, s in zip(actual, checked(expected, actual, as_of), strict=True)
    }
    dependencies = {}
    for r in expected:
        dependencies.setdefault(r["question"], []).append(r["id"])
    rows = read(folder / "scope.csv")
    results = []
    for ref, actual in zip(application_fields(), rows, strict=True):
        if not actual.get("value", "").strip() and actual.get("disposition"):
            raise ValueError("scope needs an explicit value or reason")
        ref["value"] = actual["value"]
        state = next(checked([ref], [actual], as_of))
        key = ref["question"]
        linked = dependencies.get(key, [])
        unresolved = [h for h in linked if hazard[h] != "submitted"]
        results.append(
            {
                "field": ref["field"],
                "question": key,
                "scope": state,
                "application": app[key],
                "pending_hazards": " ".join(unresolved),
                "status": "HOLD",
            }
        )
    return {
        "revision": identity["revision"],
        "status": "HOLD",
        "as_of": as_of.isoformat(),
        "scope": results,
        "hazards": hazard,
        "application": app,
    }


def make_records(folder, revision):
    write(folder / "scope.csv", list(application_fields()))
    headers = {
        "boards": "instance,gross_g,3251,3312,3313,3324,3330,3332,source,reviewer",
        "stress": "seconds,stress_mpa,condition,source",
        "segments": "id,segment,start_x_mm,start_y_mm,start_z_mm,end_x_mm,end_y_mm,end_z_mm,g_m,source,reviewer",
    }
    for key, line in headers.items():
        with (folder / (key + ".csv")).open("x") as f:
            f.write(line + "\n")
    with (folder / "offline.json").open("x") as f:
        json.dump(
            {
                "revision": revision,
                "queue": sha256((FOLDER / "queue.csv").read_bytes()).hexdigest(),
            },
            f,
            indent=2,
        )


def audit():
    queue = read(FOLDER / "queue.csv")
    if [r["id"] for r in queue] != [f"P{i}" for i in range(74, 114)]:
        raise ValueError("incomplete register")
    stock = load(FOLDER / "stock.json")
    if (
        len(stock) != 9
        or sum(r["features"] for r in stock) != 110
        or any(
            not r["valid"]
            or abs(r["volume_delta_mm3"]) > 0.02
            or abs(r["area_delta_mm2"]) > 0.02
            for r in stock
        )
    ):
        raise ValueError("unexpected molded parts")
    for row, exchange in zip(stock, load(FOLDER / "exchange.json"), strict=True):
        if (
            row["part"] != exchange["part"]
            or row["features"] != exchange["features"]
            or abs(exchange["step_volume_delta_mm3"]) > row["volume_mm3"] * 0.0001
        ):
            raise ValueError("unverified STEP exchange")
    for row in read(FOLDER / "inputs.csv"):
        if (
            sha256((DESK.parent.parent / row["path"]).read_bytes()).hexdigest()
            != row["sha256"]
        ):
            raise ValueError("changed review input " + row["path"])
    from math import isclose

    from quiver.desk_build import REFERENCE, overlaps

    rails = read(FOLDER / "rails.csv")
    if len(rails) != 108 or any(
        not isclose(float(row["predicted_v"]), float(row["spice_v"]), rel_tol=1e-7)
        for row in rails
    ):
        raise ValueError("converter regression")
    expected = overlaps(REFERENCE)
    for name in ("collisions", "adapter-assembly", "stock-assembly"):
        contacts = load(FOLDER / (name + ".json"))
        if (
            contacts["new"]
            or contacts["cleared"]
            or len(contacts["pairs"]) != 3
            or {p["pair"]: p["after_mm3"] for p in contacts["pairs"]} != expected
            or any(p["delta_mm3"] for p in contacts["pairs"])
        ):
            raise ValueError("unexpected assembly changes")
    if len(read(FOLDER / "stock-regions.csv")) != 23 or len(contacts["stock"]) != 8:
        raise ValueError("incomplete stock assembly")
    for model in ("stock", "passage", "adapter"):
        record = load(FOLDER / (model + "-summary.json"))
        if (
            record["instance_pairs"] != 3240
            or record["incomplete"]
            or record["overlaps"] != 3
        ):
            raise ValueError("incomplete pair checks")
    cases = load(FOLDER / "trials.json")
    builds = load(FOLDER / "replay.json")
    if (
        cases["revision"] != load(DESK.parent / "firmware.json")["reported_revision"]
        or cases["revision"] != builds["revision"]
        or builds["relative_root"][0] != builds["relative_root"][1]
        or cases["host_sha256"] != builds["relative_root"][0]["binary_sha256"]
    ):
        raise ValueError("SITL evidence mismatch")
    count = 0
    for (names, expected), result in zip(scenarios(), cases["cases"], strict=True):
        check = compare(expected, result["host"])
        if (
            result["overlays"] != names
            or check["matched"] != len(expected)
            or any(result[k] != v for k, v in check.items())
        ):
            raise ValueError("archive readback regression")
        count += check["matched"]
    axes = read(FOLDER / "axes.csv")
    if len(axes) != 46 or read(FOLDER / "budgets.csv") != [
        {k: str(v) for k, v in r.items()} for r in budgets(axes)
    ]:
        raise ValueError("tolerance study changed")
    return {
        "status": "HOLD",
        "archive_readbacks": count,
        "stock_bodies": len(stock),
        "axes": len(axes),
        "cases": len(read(FOLDER / "coupled.csv")),
        "native_objects": len(read(FOLDER / "libraries.csv")),
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--libraries", type=Path)
    cli.add_argument("--returned", type=Path)
    cli.add_argument("--output", type=Path)
    cli.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    opt = cli.parse_args()
    if opt.libraries:
        write(opt.libraries, list(libraries()))
    elif opt.returned and opt.output:
        results = crosscheck(opt.returned, opt.as_of)
        with opt.output.open("x") as f:
            json.dump(results, f, indent=2)
    elif opt.returned or opt.output:
        cli.error("specify both --returned and --output")
    else:
        print(audit())
