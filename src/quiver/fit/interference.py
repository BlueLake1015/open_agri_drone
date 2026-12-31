"""Static interference review between distinct placed BOM instances."""
from __future__ import annotations

from collections import Counter
import csv
from dataclasses import dataclass
from functools import cached_property
from itertools import combinations
import json
from math import isclose, isfinite

from quiver.fit.board import common_solids, overlaps, VOLUME_EPS_MM3
from quiver.placement import POSES_PATH, part_instances, records_for


@dataclass
class Body:
    solid: object

    @cached_property
    def box(self):
        return self.solid.bounding_box()

    @cached_property
    def valid(self):
        return self.solid.is_valid and self.solid.volume > 0


def instances(assembly, bom):
    """Match the selected BOM quantities, including parts with two different labels."""
    groups = part_instances(assembly)
    expected = records_for(json.loads(POSES_PATH.read_text())["parts"], assembly)
    if Counter(r["label"] for r in expected) != {k: len(v) for k, v in groups.items()}:
        raise ValueError("assembly does not contain all expected PT3 instances")
    selected = bom.by_id()
    counts = Counter()
    result = {}
    for label, parts in sorted(groups.items()):
        counts[label[:4]] += len(parts)
        for index, part in enumerate(parts, 1):
            result[f"{label}-{index}"] = part
    for key, count in counts.items():
        if key not in selected or count != selected[key].qty:
            raise ValueError(f"{key}: CAD instances disagree with selected BOM")
    if not result:
        raise ValueError("assembly has no BOM instances")
    return result


INTERFACES = {
    ("1211", "2311"): "Beam and mount hardware",
    ("1212", "2311"): "Beam and mount hardware",
    ("1411", "2313"): "Arm connector and cover",
    ("1412", "3111"): "Arm and motor",
    ("2311", "3310"): "Main board stack",
    ("2312", "3320"): "Battery board stack",
    ("2313", "2411"): "Cover and enclosure",
    ("2321", "3290"): "Sensor seating",
    ("2411", "2420"): "Enclosure hinge",
    ("2412", "2420"): "Enclosure hinge",
    ("3111", "3112"): "Propeller hub",
    ("3111", "3122"): "Propeller hub",
    ("2312", "3410"): "Battery fit",
    ("2313", "3410"): "Battery fit",
    ("3320", "3410"): "Battery fit",
}


def compare(left, right):
    """Retain the valid regions from each solid pair, even on an incomplete check."""
    candidates = [(i, j) for i, a in enumerate(left) for j, b in enumerate(right)
                  if overlaps(a.box, b.box)]
    if not candidates:
        return None
    return check_candidates(left, right, candidates)


def check_candidates(left, right, candidates):
    invalid = failed = 0
    regions = []
    volume = 0.0
    for i, j in candidates:
        a, b = left[i], right[j]
        if not a.valid or not b.valid:
            invalid += 1
            continue
        try:
            pieces = common_solids(a.solid, b.solid)
            located = [(i, j, piece.volume, piece.bounding_box()) for piece in pieces if piece.volume > 0]
        except (RuntimeError, ValueError):
            failed += 1
            continue
        volume += sum(piece[2] for piece in located)
        regions.extend(located)
    return dict(candidate_pairs=len(candidates), invalid_pairs=invalid, failed_pairs=failed,
                overlap_sum_mm3=round(volume, 7), overlap=volume > VOLUME_EPS_MM3), regions


def write_regions(output, regions):
    with (output / "regions.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["left", "right", "left_solid", "right_solid", "region", "volume_mm3",
                         "xmin_mm", "ymin_mm", "zmin_mm", "xmax_mm", "ymax_mm", "zmax_mm"])
        writer.writerows(regions)


def scan(parts, output, *, jobs=1):
    if type(jobs) is not int or jobs < 1:
        raise ValueError("jobs must be a positive integer")
    output.mkdir()
    shapes = {}
    regions = []
    for name, part in parts.items():
        solids = part.solids()
        if not solids:
            raise ValueError(f"{name}: no solid geometry")
        shapes[name] = [Body(s) for s in solids]
    if jobs > 1:
        from quiver.fit.parallel import evaluate
        parallel = evaluate(parts, jobs)
    pairs = len(parts) * (len(parts) - 1) // 2
    summary = dict(instances=len(parts), instance_pairs=pairs, separated=0, candidates=0,
                   overlaps=0, incomplete=0)
    with (output / "pairs.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["left", "right", "candidate_pairs",
                                "invalid_pairs", "failed_pairs", "overlap_sum_mm3", "overlap"],
                                lineterminator="\n")
        writer.writeheader()
        for i, j in combinations(sorted(shapes), 2):
            result = parallel.get((i, j)) if jobs > 1 else compare(shapes[i], shapes[j])
            if result is None:
                summary["separated"] += 1
                continue
            row, pieces = result
            if row["overlap"]:
                for n, (a, b, volume, box) in enumerate(pieces):
                    regions.append([i, j, a, b, n, round(volume, 9),
                                    *(round(x, 6) for x in (*box.min, *box.max))])
            writer.writerow(dict(left=i, right=j, **row))
            stream.flush()
            summary["candidates"] += 1
            summary["overlaps"] += int(row["overlap"])
            summary["incomplete"] += int(bool(row["invalid_pairs"] or row["failed_pairs"]))
    write_regions(output, regions)
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print("Assembly interference", summary, flush=True)
    return int(bool(summary["overlaps"] or summary["incomplete"]))


def attach_regions(rows, path):
    """Reject stale, orphaned or partial region records before publishing a review."""
    hits = {}
    for row in rows:
        if row["overlap"] == "True":
            key = row["left"], row["right"]
            row["interface"] = INTERFACES.get((key[0][:4], key[1][:4]), "Other")
            row["regions"] = []
            hits[key] = row
    with path.open(newline="", encoding="utf-8") as stream:
        for piece in csv.DictReader(stream):
            row = hits.get((piece.pop("left"), piece.pop("right")))
            if row is None or int(piece["region"]) != len(row["regions"]):
                raise ValueError("unexpected interference region")
            for axis in "xyz":
                lo, hi = (float(piece[f"{axis}{end}_mm"]) for end in ("min", "max"))
                if not (isfinite(lo) and isfinite(hi) and lo <= hi):
                    raise ValueError("invalid interference bounds")
            if float(piece["volume_mm3"]) < 0:
                raise ValueError("negative region volume")
            row["regions"].append(piece)
    for row in hits.values():
        measured = sum(float(r["volume_mm3"]) for r in row["regions"])
        if not isclose(measured, float(row["overlap_sum_mm3"]), abs_tol=1e-7, rel_tol=0):
            raise ValueError("incomplete or inconsistent interference regions")


def render(output, profile):
    """Render a portable review. Older scans have no region coordinates."""
    from quiver.bom import REPO_ROOT
    template = (REPO_ROOT / "profiles/templates/interference.html.in").read_text(encoding="utf-8")
    summary = json.loads((output / "summary.json").read_text())
    with (output / "pairs.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != summary["candidates"]:
        raise ValueError("incomplete interference report")
    if (output / "regions.csv").exists():
        attach_regions(rows, output / "regions.csv")
    data = json.dumps(dict(profile=profile, summary=summary, rows=rows), allow_nan=False)
    (output / "review.html").write_text(
        template.replace("__SCAN_DATA__", data.replace("<", "\\u003c")), encoding="utf-8")
