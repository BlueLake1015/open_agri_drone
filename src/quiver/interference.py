"""Static interference review between distinct placed BOM instances."""
from __future__ import annotations

from collections import Counter
import csv
from dataclasses import dataclass
from functools import cached_property
from itertools import combinations
import json

from quiver.board_fit import common_volume, overlaps, VOLUME_EPS_MM3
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


def compare(left, right):
    """Check all intersecting boxes. Keep uncertainty separate from measured overlap."""
    candidates = [(a, b) for a in left for b in right if overlaps(a.box, b.box)]
    if not candidates:
        return None
    invalid = failed = 0
    volume = 0.0
    for a, b in candidates:
        if not a.valid or not b.valid:
            invalid += 1
            continue
        try:
            volume += common_volume(a.solid, b.solid)
        except (RuntimeError, ValueError):
            failed += 1
    return dict(candidate_pairs=len(candidates), invalid_pairs=invalid, failed_pairs=failed,
                overlap_sum_mm3=round(volume, 7), overlap=volume > VOLUME_EPS_MM3)


def scan(parts, output):
    output.mkdir()
    shapes = {}
    for name, part in parts.items():
        solids = part.solids()
        if not solids:
            raise ValueError(f"{name}: no solid geometry")
        shapes[name] = [Body(s) for s in solids]
    pairs = len(parts) * (len(parts) - 1) // 2
    summary = dict(instances=len(parts), instance_pairs=pairs, separated=0, candidates=0,
                   overlaps=0, incomplete=0)
    with (output / "pairs.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["left", "right", "candidate_pairs",
                                "invalid_pairs", "failed_pairs", "overlap_sum_mm3", "overlap"],
                                lineterminator="\n")
        writer.writeheader()
        for i, j in combinations(sorted(shapes), 2):
            row = compare(shapes[i], shapes[j])
            if row is None:
                summary["separated"] += 1
                continue
            writer.writerow(dict(left=i, right=j, **row))
            stream.flush()
            summary["candidates"] += 1
            summary["overlaps"] += int(row["overlap"])
            summary["incomplete"] += int(bool(row["invalid_pairs"] or row["failed_pairs"]))
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print("Assembly interference", summary, flush=True)
    return int(bool(summary["overlaps"] or summary["incomplete"]))


def render(output, profile):
    """Render a portable view from the same two reports used for regression checks."""
    from quiver.bom import REPO_ROOT
    template = (REPO_ROOT / "profiles/interference.html.in").read_text(encoding="utf-8")
    summary = json.loads((output / "summary.json").read_text())
    with (output / "pairs.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != summary["candidates"]:
        raise ValueError("incomplete interference report")
    data = json.dumps(dict(profile=profile, summary=summary, rows=rows), allow_nan=False)
    (output / "review.html").write_text(
        template.replace("__SCAN_DATA__", data.replace("<", "\\u003c")), encoding="utf-8")
