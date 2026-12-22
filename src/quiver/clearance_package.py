"""Combine the two independent clearance study builds and the separate native PCB candidate."""
import argparse
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

from quiver import inspection_review
from quiver.board_fit import read_solids, write_csv
from quiver.board_review import count_findings
from quiver.board_proofs import check_positions
from quiver.bom import REPO_ROOT
from quiver.network_review import read
from quiver.readiness import purchasing
from quiver.review_package import pack, read_run
from quiver.variant import profile_path, write_review

EVIDENCE = REPO_ROOT/"verification/clearance-study"


def compare_runs(first, second):
    manifests = []
    for folder in (first, second):
        name, items = read_run(folder)
        if name != "clearance-study" or (folder/"profile.yaml").read_bytes() != (profile_path(name)/"profile.yaml").read_bytes():
            raise ValueError("unexpected study profile")
        data = json.loads((folder/"design.json").read_text())
        for key, digest in data["sketches"].items():
            if sha256((profile_path(name)/"sketches"/f"{key}.json").read_bytes()).hexdigest() != digest:
                raise ValueError("changed sketch")
        for model in data["models"].values():
            if model["path"] == "models/2412_review_candidate.step":
                # read_run checked the original digest. Only ignore the export timestamp.
                raw = (folder/model["path"]).read_bytes()
                normalized = re.sub(rb"(FILE_NAME\('Open CASCADE Shape Model',')[-0-9T:]+", rb"\1", raw)
                model["sha256"] = sha256(normalized).hexdigest()
        manifests.append(data)
    if manifests[0] != manifests[1] or (first/"bom.csv").read_bytes() != (second/"bom.csv").read_bytes():
        raise ValueError("inconsistent design runs")
    if (first/"mass/groups.yaml").read_bytes() != (profile_path(name)/"mass-groups.yaml").read_bytes():
        raise ValueError("changed supplier sets")
    for record in ("reliefs.csv", "interference/summary.json", "interference/pairs.csv",
                   "interference/regions.csv", "mass/distribution.json", "mass/instances.csv",
                   "mass/budget.json", "printing.json"):
        if (first/record).read_bytes() != (EVIDENCE/Path(record).name).read_bytes():
            raise ValueError(f"{record} differs from reviewed data")
    for record in ("harness.csv", "harness-pins.csv", "harness-terminals.csv", "harness-stock.csv",
                   "circuits.csv", "sourcing.csv", "endpoints.csv", "rules.csv", "battery-drills.csv"):
        if read(second/"boards"/record) != read(EVIDENCE.parent/record):
            raise ValueError(f"{record} changed in independent board audit")
    contacts = read(second/"battery-fit/contacts.csv")
    regions = read(first/"interference/regions.csv")
    for a, b in zip(regions, contacts, strict=True):
        if (a["left"][:4] != b["part"] or a["right"][:4] != "3410" or a["region"] != b["piece"]
                or a["left_solid"] != b["part_solid"] or a["right_solid"] != b["battery_solid"]
                or any(a[k] != b[k] for k in a if k.endswith("_mm"))
                or not isclose(float(a["volume_mm3"]), float(b["volume_mm3"]), rel_tol=1e-6, abs_tol=1e-6)):
            raise ValueError("battery contact mismatch")
    return items


def step_check(folder):
    """Measure exchange drift separately from the native intersection checks."""
    records = read(folder/"summary.csv")
    if [r["part"] for r in records] != ["2312", "2313", "3320"]:
        raise ValueError("unexpected battery contact inventory")
    for r in records:
        expected = r["part"]+"_against_3410.step"
        if r["file"] != expected:
            raise ValueError("unexpected battery contact filename")
        solids = read_solids(folder/expected)
        native = float(r["overlap_sum_mm3"])
        exported = sum(s.volume for s in solids)
        if (len(solids) != int(r["pieces"]) or any(not s.is_valid or s.volume <= 0 for s in solids)
                or not isclose(exported, native, rel_tol=0.0001)):
            raise ValueError(f"{expected}: check STEP round trip")
        yield dict(part=r["part"], regions=len(solids), native_mm3=native, step_mm3=round(exported, 8),
                   delta_mm3=round(exported-native, 8), role="display only")


def verify_candidate(folder):
    expected = json.loads((EVIDENCE/"candidate.json").read_text())
    if json.loads((folder/"candidate.json").read_text()) != expected:
        raise ValueError("expected the reviewed candidate, use --recorded-fills to replay archived fills")
    layout, = (folder/"main_pcb").glob("*.kicad_pcb")
    for key, path in (("layout", layout), ("schematic", layout.with_suffix(".kicad_sch"))):
        if sha256(path.read_bytes()).hexdigest() != expected[key+"_sha256"]:
            raise ValueError(f"changed candidate {key}")
    for kind in ("erc", "drc"):
        report = json.loads((folder/f"candidate-{kind}.json").read_text())
        if count_findings(report, kind):
            raise ValueError(f"inspect candidate {kind}")
    positions = read(folder/"candidate/placement-review.csv")
    check_positions(layout.read_text(), positions)
    if len(positions) != expected["placements"]:
        raise ValueError("missing placement rows")
    for kind, record in expected["drills"].items():
        file, = (folder/"candidate").glob(f"*-{kind}.drl")
        commands = "\n".join(line for line in file.read_text().splitlines() if not line.startswith(";"))
        if sha256(commands.encode()).hexdigest() != record["command_sha256"]:
            raise ValueError("changed drill commands")


def bundle(first, second, candidate, target):
    for folder in (first, second, candidate):
        if target.resolve().is_relative_to(folder.resolve()) or any(p.is_symlink() for p in folder.rglob("*")):
            raise ValueError("unexpected output path or link")
    items = compare_runs(first, second)
    verify_candidate(candidate)
    sheet = inspection_review.template(first/"geometry")
    drift = list(step_check(second/"battery-fit"))
    with TemporaryDirectory() as work:
        run = Path(work)/"review"
        shutil.copytree(first, run)
        for key in ("boards", "board-fit", "battery-fit", "arms.csv", "hinges.csv"):
            if (second/key).is_file():
                shutil.copyfile(second/key, run/key)
            else:
                shutil.copytree(second/key, run/key)
        shutil.copytree(candidate, run/"PCB-CANDIDATE-HOLD")
        shutil.copytree(EVIDENCE, run/"clearance-study")
        for name in ("CLEARANCE.md", "VALIDATION.md"):
            shutil.copyfile(EVIDENCE.parent/name, run/name)
        for name in ("pcb-price-samples.csv", "stock-price-samples.csv"):
            shutil.copyfile(REPO_ROOT/"bom"/name, run/name)
        inspection_review.write(run/"worksheet.csv", sheet)
        write_csv(run/"battery-fit/roundtrip.csv", drift)
        write_csv(run/"quotes.csv", list(purchasing(items)))
        write_review(run, "clearance-study", 1)
        report = run/"review.md"
        report.write_text("**HOLD for manufacture and operation.** [Study notes](CLEARANCE.md) · "
                          "[Editable main PCB comparison](PCB-CANDIDATE-HOLD/main_pcb/REVIEW_ONLY.md) · "
                          "[Inspection form](worksheet.csv) · [Hole map](clearance-study/holes.svg) · "
                          "[Quotes](quotes.csv)\n\n"+report.read_text())
        pack([run], target)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("mechanical", "boards", "candidate"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--output", type=Path, required=True)
    opt = cli.parse_args()
    bundle(opt.mechanical, opt.boards, opt.candidate, opt.output)
