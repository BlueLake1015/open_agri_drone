"""Rebuild a desk export locally and compare settings and measured overlaps."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import yaml

from quiver.bom import REPO_ROOT
from quiver.network_review import read
from quiver.variant import profile_path, resolve, run

BASE = profile_path("clearance-study")
REFERENCE = REPO_ROOT / "verification/clearance-study"
FILES = {"profile.yaml", "sketches/2341.json", "mass-groups.yaml"}


def unpack(archive, directory):
    with ZipFile(archive) as z:
        if (
            len(z.infolist()) != len(FILES)
            or set(z.namelist()) != FILES
            or any(f.file_size > 500000 for f in z.infolist())
        ):
            raise ValueError("expected an offline desk profile archive")
        data = {n: z.read(n) for n in FILES}
    for path in FILES - {"profile.yaml"}:
        if data[path] != (BASE / path).read_bytes():
            raise ValueError(f"{path} changed since review")
    settings = json.loads(data["profile.yaml"])
    reference = yaml.safe_load((BASE / "profile.yaml").read_text())
    adjustable = {
        "stock",
        "spacer_depth_mm",
        "lower_head_envelope_mm",
        "arm_edge_mm",
        "post_height_mm",
        "surface_pads_mm",
    }

    def fixed(obj):
        return {k: v for k, v in obj.items() if k not in adjustable}

    if not isinstance(settings, dict) or fixed(settings) != fixed(reference):
        raise ValueError("use the original F9P desk baseline")
    directory.mkdir()
    (directory / "sketches").mkdir()
    for path, raw in data.items():
        (directory / path).write_bytes(raw)
    return resolve(directory)


def changes(before, after, key=""):
    if isinstance(before, dict) and isinstance(after, dict):
        for k in sorted(before.keys() | after.keys()):
            yield from changes(before.get(k), after.get(k), f"{key}.{k}".strip("."))
    elif before != after:
        yield {"setting": key, "before": before, "after": after}


def overlaps(folder, prefix=""):
    summary = json.loads((folder / (prefix + "summary.json")).read_text())
    rows = read(folder / (prefix + "pairs.csv"))
    if (
        summary["instances"] != 81
        or summary["instance_pairs"] != 3240
        or summary["incomplete"]
        or summary["candidates"] != len(rows)
        or len(rows) + summary["separated"] != 3240
        or any(int(r["failed_pairs"]) or int(r["invalid_pairs"]) for r in rows)
    ):
        raise ValueError("incomplete assembly check")
    pairs = {
        r["left"] + " / " + r["right"]: float(r["overlap_sum_mm3"])
        for r in rows
        if r["overlap"] == "True"
    }
    if len(pairs) != summary["overlaps"] or any(
        not 0 < x < 1e12 for x in pairs.values()
    ):
        raise ValueError("overlap report inconsistent")
    return pairs


def compare(folder):
    a = overlaps(REFERENCE)
    b = overlaps(folder / "interference")
    before = yaml.safe_load((BASE / "profile.yaml").read_text())
    after = yaml.safe_load((folder / "profile.yaml").read_text())
    return {
        "status": "HOLD",
        "settings": list(changes(before, after)),
        "new": sorted(b.keys() - a.keys()),
        "cleared": sorted(a.keys() - b.keys()),
        "pairs": [
            {
                "pair": k,
                "before_mm3": a.get(k, 0),
                "after_mm3": b.get(k, 0),
                "delta_mm3": round(b.get(k, 0) - a.get(k, 0), 7),
            }
            for k in sorted(a.keys() | b.keys())
        ],
    }


def regenerate(archive, jobs, full=False):
    if jobs < 1:
        raise ValueError("positive job count required")
    with TemporaryDirectory() as work:
        name = "desk-" + sha256(archive.read_bytes()).hexdigest()[:12]
        profile = unpack(archive, Path(work) / name)
        status, result = run(
            profile, parts=True, interference=full, viewer=full, jobs=jobs
        )
        if full:
            report = compare(result)
            (result / "comparison.json").write_text(
                json.dumps(report, indent=2, allow_nan=False) + "\n"
            )
        return status, result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument(
        "--full",
        action="store_true",
        help="also recompute interference and 3D assembly",
    )
    cli.add_argument("--jobs", type=int, default=4)
    args = cli.parse_args()
    status, folder = regenerate(args.archive, args.jobs, args.full)
    print(folder)
    raise SystemExit(status)
