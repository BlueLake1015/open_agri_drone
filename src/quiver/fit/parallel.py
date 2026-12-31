"""Optional process isolation for expensive static assembly comparisons."""
from collections import defaultdict, namedtuple
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from itertools import combinations
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory

from OCP.BinTools import BinTools

from quiver.fit.board import overlaps, VOLUME_EPS_MM3
from quiver.common import read_binary
from quiver.fit.interference import Body, check_candidates

Bounds = namedtuple("Bounds", "min max")


def bounds(box):
    return Bounds(tuple(box.min), tuple(box.max))


@lru_cache(maxsize=10)
def bodies(path):
    return [Body(s) for s in read_binary(path).solids()]


def measure(path):
    return [bounds(s.box) for s in bodies(path)]


def compare_chunk(task):
    left, right, indices = task
    result, regions = check_candidates(bodies(left), bodies(right), indices)
    return (result["invalid_pairs"], result["failed_pairs"],
            [(a, b, v, bounds(box)) for a, b, v, box in regions])


def evaluate(parts, jobs):
    """Use binary solids for IPC and reduce in original index order, never completion order."""
    names = sorted(parts)
    with TemporaryDirectory() as work:
        paths = {name: Path(work) / f"{i}.binbrep" for i, name in enumerate(names)}
        for key, path in paths.items():
            if not BinTools.Write_s(parts[key].wrapped, str(path)):
                raise ValueError(f"{key}: failed to export worker geometry")
        with ProcessPoolExecutor(jobs, mp_context=get_context("spawn")) as workers:
            boxes = dict(zip(names, workers.map(measure, paths.values()), strict=True))
            for key, group in boxes.items():
                if len(group) != len(parts[key].solids()):
                    raise ValueError(f"{key}: solid count changed in transit")
            groups = defaultdict(list)
            tasks = []
            for i, j in combinations(names, 2):
                pairs = [(a, b) for a, left in enumerate(boxes[i])
                         for b, right in enumerate(boxes[j]) if overlaps(left, right)]
                for offset in range(0, len(pairs), 12):
                    tasks.append((i, j, pairs[offset:offset+12]))
            tasks.sort(key=lambda t: -len(t[2]))
            work_items = [(paths[i], paths[j], hits) for i, j, hits in tasks]
            for (i, j, hits), result in zip(tasks, workers.map(compare_chunk, work_items), strict=True):
                groups[i, j].append((len(hits), *result))

    results = {}
    for pair, chunks in groups.items():
        rows = [r for _, _, _, regions in chunks for r in regions]
        rows.sort(key=lambda r: r[:2])
        volume = sum((r[2] for r in rows), 0.0)
        results[pair] = dict(candidate_pairs=sum(t[0] for t in chunks),
                             invalid_pairs=sum(t[1] for t in chunks),
                             failed_pairs=sum(t[2] for t in chunks),
                             overlap_sum_mm3=round(volume, 7), overlap=volume > VOLUME_EPS_MM3), rows
    return results
