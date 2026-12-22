"""Bundle completed profile runs and compare their BOM, checks and cost coverage."""
from __future__ import annotations

import argparse
import csv
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from quiver.bom import REPO_ROOT


def read_run(folder):
    manifest = json.loads((folder / "design.json").read_text())
    with (folder / "bom.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    data = {row["id"]: row for row in rows}
    if not data or len(data) != len(rows) or set(data) != manifest["parts"].keys():
        raise ValueError(f"{folder}: BOM and profile IDs differ")
    if not (folder / "review.md").is_file() or not (folder / "profile.yaml").is_file():
        raise ValueError(f"{folder}: missing review or input profile")
    sketches = {p.stem: sha256(p.read_bytes()).hexdigest()
                for p in (folder / "sketches").glob("*.json")}
    if sketches != manifest.get("sketches", {}):
        raise ValueError(f"{folder}: input sketches changed since the build")
    for record in manifest["models"].values():
        if record["base"] == "review":
            source = (folder / record["path"]).resolve()
            if not source.is_relative_to(folder.resolve()) or sha256(source.read_bytes()).hexdigest() != record["sha256"]:
                raise ValueError(f"{folder}: derived model has changed")
    return manifest["profile"], data


def costs(rows):
    subtotal = Decimal(0)
    missing = 0
    for row in rows.values():
        if row["qty_order"] == "0":
            continue
        if row["order_cost_usd"]:
            amount = Decimal(row["order_cost_usd"])
            if not amount.is_finite() or amount < 0:
                raise ValueError("invalid order cost")
            subtotal += amount
        else:
            missing += 1
    return subtotal, missing


def compare(runs, work):
    lines = ["# Quiver PT3 design review", "",
             "Each link opens an independent snapshot. Skipped checks provide no evidence. "
             "Costs include only priced order lines and can differ in coverage. "
             "These files have no fabrication or operational approval.", "",
             "| Run | Priced subtotal (USD) | Unpriced lines | Reported checks |",
             "| --- | ---: | ---: | --- |"]
    baseline = None
    with (work / "differences.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["run", "id", "field", "first_run", "selected_run"])
        for index, folder in enumerate(runs, 1):
            profile, data = read_run(folder)
            subtotal, missing = costs(data)
            checks = [name for name in ("geometry", "boards", "board-fit", "mount-fit", "battery-fit", "interference", "mass")
                      if (folder / name).is_dir()]
            lines.append(f"| [{index}. {profile}](run-{index}/review.md) | {subtotal:,.2f} | "
                         f"{missing} | {', '.join(checks) or 'BOM only'} |")
            if baseline is None:
                baseline = data
                continue
            for key in sorted(baseline.keys() | data.keys()):
                if key not in data or key not in baseline:
                    writer.writerow([index, key, "selected", key in baseline, key in data])
                    continue
                for field, value in data[key].items():
                    if baseline[key][field] != value:
                        writer.writerow([index, key, field, baseline[key][field], value])
    lines += ["", "[BOM differences from run 1](differences.csv) · [File checksums](SHA256SUMS)",
              "", "This package contains generated review data. See the [upstream project]"
              "(https://github.com/Arrow-air/project-quiver/tree/0369b5709471519e26dd1567eeefb281d13db6d1)"
              " and the enclosed license. The profile settings and manifests describe local changes."]
    (work / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def pack(runs, output):
    if not runs or any(output.resolve().is_relative_to(p.resolve()) for p in runs):
        raise ValueError("select at least one run and an output outside the runs")
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        work = Path(temp)
        compare(runs, work)
        files = [(REPO_ROOT / "LICENSE", "LICENSE"), (work / "README.md", "README.md"),
                 (work / "differences.csv", "differences.csv")]
        for number, folder in enumerate(runs, 1):
            for path in sorted(folder.rglob("*")):
                if path.is_symlink():
                    raise ValueError(f"unexpected symlink {path}")
                if path.is_file():
                    files.append((path, f"run-{number}/" + path.relative_to(folder).as_posix()))
        checksums = []
        bundle = work / "package.zip"
        with ZipFile(bundle, "x", compression=ZIP_DEFLATED) as archive:
            for path, name in files:
                digest = sha256()
                with path.open("rb") as src, archive.open(name, "w", force_zip64=True) as dst:
                    while chunk := src.read(1024 * 1024):
                        dst.write(chunk)
                        digest.update(chunk)
                checksums.append(f"{digest.hexdigest()}  {name}\n")
            archive.writestr("SHA256SUMS", "".join(checksums))
        with ZipFile(bundle) as archive:
            if archive.testzip() is not None:
                raise ValueError("archive integrity check failed")
        output.hardlink_to(bundle)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+", help="completed profile build directories")
    parser.add_argument("--output", type=Path, required=True, help="new ZIP file")
    args = parser.parse_args()
    pack(args.runs, args.output)
    print(args.output)
