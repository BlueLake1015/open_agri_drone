"""Cross-check the rib sweep against the separately regenerated assembly meshes."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from quiver.bay_refinement import LEVELS
from quiver.board_fit import write_csv
from quiver.structural_parts import tetra


def compare(a, b):
    if a.p.shape != b.p.shape or a.t.shape != b.t.shape:
        raise ValueError("mesh counts differ")
    distance, indices = cKDTree(a.p.T).query(b.p.T)
    if np.max(distance) > 1e-8 or len(np.unique(indices)) != len(indices):
        raise ValueError("mesh nodes differ")

    def cells(nodes):
        ordered = np.sort(nodes.T, axis=1)
        return ordered[np.lexsort(ordered.T)]

    if not np.array_equal(cells(a.t), cells(indices[b.t])):
        raise ValueError("mesh cells differ")
    return float(np.max(distance))


def compare_levels(sweep, assembly):
    for level in ("coarse", "medium", "fine"):
        mesh = LEVELS[level][:2]
        a = tetra(sweep / level / "7/mount.brep", *mesh)
        b = tetra(assembly / "models/2312-trial.brep", *mesh)
        yield {
            "level": level,
            "nodes": a.nvertices,
            "elements": a.nelements,
            "max_distance_mm": compare(a, b),
        }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("sweep", type=Path)
    cli.add_argument("assembly", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    if args.output.exists():
        cli.error("choose a new path")
    write_csv(args.output, list(compare_levels(args.sweep, args.assembly)))
