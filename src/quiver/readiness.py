"""Bundle an interface-study run, its independent evidence and isolated PCB inspection files."""
from __future__ import annotations

import argparse
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from quiver.bom import REPO_ROOT
from quiver.board_fit import write_csv
from quiver.network_review import read
from quiver.review_package import costs, pack, read_run
from quiver.variant import compatibility, editor, profile_path, resolve

RECORDS = REPO_ROOT/"verification"
EVIDENCE = RECORDS/"interface-study"


def check_files(directory):
    manifest = directory/"SHA256SUMS"
    expected = {}
    for line in manifest.read_text().splitlines():
        digest, name = line.split("  ", 1)
        if name in expected:
            raise ValueError("duplicate plot record")
        expected[name] = digest
    paths = list(directory.rglob("*"))
    if any(p.is_symlink() for p in paths):
        raise ValueError("unexpected link in plot set")
    actual = {p.relative_to(directory).as_posix():sha256(p.read_bytes()).hexdigest()
              for p in paths if p.is_file() and p != manifest}
    if not expected or actual != expected:
        raise ValueError("missing, changed or unexpected inspection file")


def verify_profile(folder, plots):
    name, items = read_run(folder)
    if name != "interface-study" or (folder/"profile.yaml").read_bytes() != (profile_path(name)/"profile.yaml").read_bytes():
        raise ValueError("expected the reviewed interface-study profile")
    check_files(plots)
    manifest = json.loads((folder/"design.json").read_text())
    if set(manifest["sketches"]) != {"2341"}:
        raise ValueError("unexpected interface sketch set")
    for key, digest in manifest["sketches"].items():
        if sha256((profile_path(name)/"sketches"/f"{key}.json").read_bytes()).hexdigest() != digest:
            raise ValueError("profile sketches changed")
    if (folder/"mass/groups.yaml").read_bytes() != (profile_path(name)/"mass-groups.yaml").read_bytes():
        raise ValueError("mass groups changed")
    observed = json.loads((plots/"inspection.json").read_text())
    if observed != json.loads((EVIDENCE/"inspection.json").read_text()):
        raise ValueError("inspection inventory changed")
    for board in observed:
        key = board["id"]
        digest = board["layout_sha256"]
        layout = REPO_ROOT/items[key]["design_ref"]/compatibility()["board_models"][key]["layout"]
        if (digest != sha256(layout.read_bytes()).hexdigest()
                or digest != compatibility()["board_models"][key]["layout_sha256"]
                or digest != manifest["pairings"]["board_models"][key]["layout_sha256"]):
            raise ValueError("inspection set and profile layout hashes differ")
    for path, record in (("mass/summary.json","mass.json"), ("mass/budget.json","budget.json"),
                         ("printing.json","printing.json"), ("interference/summary.json","summary.json")):
        if json.loads((folder/path).read_text()) != json.loads((EVIDENCE/record).read_text()):
            raise ValueError(f"{path} differs from the archived scenario")
    sitl = json.loads((EVIDENCE/"sitl.json").read_text())
    firmware = json.loads((RECORDS/"firmware.json").read_text())
    if (sitl["revision"] != firmware["reported_revision"] or sitl["mismatched"] or
            any(sitl[t]["armed"] or not sitl[t]["standby_confirmed"] for t in ("baseline","trial"))):
        raise ValueError("incomplete or different SITL comparison")
    for label in ("baseline", "trial"):
        if sitl[label]["received"].keys() != sitl["requested"].keys():
            raise ValueError("incomplete parameter comparison")
    for key, digest in firmware["files"].items():
        if sha256((REPO_ROOT/"docs/Operations/firmware"/key).read_bytes()).hexdigest() != digest:
            raise ValueError("firmware inputs differ from inventory")
    for name in ("pairs.csv", "regions.csv"):
        saved = read(EVIDENCE/name)
        actual = read(folder/"interference"/name)
        fields = ["left","right","overlap"] if name=="pairs.csv" else ["left","right","left_solid","right_solid"]
        def signature(rows):
            return sorted(tuple(r[k] for k in fields) for r in rows)
        if signature(saved) != signature(actual):
            raise ValueError(f"{name} has a different contact inventory")
    return items


def purchasing(items):
    for key, r in sorted(items.items()):
        if r["qty_order"] == "0":
            continue
        yield dict(id=key, item=r["name"], qty_order=r["qty_order"], supplier=r["supplier"],
                   part=r["supplier_part_number"], existing_usd=r["order_cost_usd"],
                   status="indicative only" if r["order_cost_usd"] else "quote missing",
                   alternate_supplier="", alternate_part="", evidence_url="", quoted_total_usd="", quote_date="")


def price_sample(sourcing, prices):
    total = Decimal(0)
    seen = set()
    for row in prices:
        key = row["board"], row["mpn"]
        refs = {r["ref"] for r in sourcing if (r["board"], r["source_mpn"]) == key}
        price = Decimal(row["unit_usd"])
        if (not refs or refs != set(row["references"].split()) or len(refs) != int(row["qty"])
                or not price.is_finite() or price <= 0 or key in seen):
            raise ValueError("check the price sample against current references")
        seen.add(key)
        total += price * len(refs)
    if not seen:
        raise ValueError("missing price sample")
    return total


def summarize(folder, items):
    boards = folder/"boards"
    contacts = json.loads((folder/"interference/summary.json").read_text())
    pairs = read(folder/"interference/pairs.csv")
    if (len(pairs) != contacts["candidates"] or contacts["incomplete"] or
            sum(r["overlap"] == "True" for r in pairs) != contacts["overlaps"]):
        raise ValueError("incomplete or changed pair ledger")
    harnesses = read(boards/"harness.csv")
    if len(harnesses) != 28:
        raise ValueError("incomplete harness register")
    issues = [r for r in harnesses if r["section_review"] not in
              ("manual pin verification needed", "premade SMA, verify cable")
              or r["reference_review"] not in ("references present","external only")]
    budget = json.loads((EVIDENCE/"distribution.json").read_text())
    partial, missing = costs(items)
    rules = read(boards/"rules.csv")
    return dict(status="HOLD", scope="Engineering review only. No manufacturing or operational approval.",
                overlaps=contacts["overlaps"], regions=len(read(folder/"interference/regions.csv")),
                board_errors=sum(int(r["count"]) for r in rules if r["severity"]=="error"),
                board_warnings=sum(int(r["count"]) for r in rules if r["severity"]=="warning"),
                projected_spacing_errors=len(json.loads((boards/"courtyards.json").read_text())["errors"]),
                harness_flags=len(issues), unassigned_instances=len(budget["missing"]),
                pcb_candidates=sum(r["status"]=="candidate" for r in read(boards/"sourcing.csv")),
                firmware_review=json.loads((RECORDS/"detail-review/parameter-context.json").read_text())["unresolved"],
                separate_pcb_sample_usd=str(price_sample(read(boards/"sourcing.csv"),
                                                        read(EVIDENCE/"alternate-prices.csv"))),
                historical_priced_subtotal_usd=str(partial), unpriced_order_lines=missing)


def bundle(folder, plots, target):
    items = verify_profile(folder, plots)
    result = summarize(folder, items)
    with TemporaryDirectory() as work:
        run = Path(work)/"review"
        if any(p.is_symlink() for p in folder.rglob("*")):
            raise ValueError("links in review source")
        shutil.copytree(folder, run)
        editor(resolve(profile_path("interface-study")), destination=run/"posts.html")
        shutil.copytree(plots, run/"PCB-HOLD")
        shutil.copytree(EVIDENCE, run/"interface-study")
        for file in ("OPEN_ITEMS.md", "VALIDATION.md", "INTERFACES.md"):
            shutil.copyfile(RECORDS/file, run/file)
        write_csv(run/"quotes.csv", list(purchasing(items)))
        (run/"status.json").write_text(json.dumps(result, indent=2)+"\n")
        report = run/"review.md"
        report.write_text("**HOLD — inspection files only.** [Current status](status.json) · "
                          "[Findings](INTERFACES.md) · [Validation plan](VALIDATION.md) · "
                          "[Beacon post editor](posts.html) · "
                          "[Quotation worksheet](quotes.csv)\n\n"+report.read_text())
        pack([run], target)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("run", type=Path)
    cli.add_argument("plots", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    opt = cli.parse_args()
    print(json.dumps(bundle(opt.run, opt.plots, opt.output), indent=2))
