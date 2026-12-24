"""Condense the PT3 frame at the three mounting holes and replay the old probe fixture."""

import argparse
import json
from pathlib import Path

import numpy as np

from quiver.bay_refinement import fixture, solids
from quiver.bom import REPO_ROOT, load_bom
from quiver.network_review import read
from quiver.structural import DEFAULT, LEVELS, solve, validate
from quiver.structural_frame import Frame
from quiver.structural_parts import component

BASE = ["base-91", "base0", "base91"]


def support(settings, level):
    size, _, segments = LEVELS[level - 1]
    bom = load_bom().by_id()
    parts = [
        component(
            key, REPO_ROOT / bom[key].design_ref, settings["plate"], size, segments
        )
        for key in ("1111", "1112", "1113")
    ]
    frame = Frame(parts, settings, include_bay=False)
    ids = [frame.names.index("1112." + k) for k in BASE]
    frame.loads = {name: {i: 1} for i, name in zip(ids, BASE)}
    result = {}
    for ratio in settings["ratios"]:
        fields, _, error, _ = solve(frame, ratio)
        c = fields[ids]
        np.linalg.cholesky(c)
        result[str(ratio)] = {
            "compliance_mm_n": ((c + c.T) / 2).tolist(),
            "residual_n": max(error),
        }
    return result


def replay(settings, assembly, foundation):
    # Independent old saddle-point method, with 65-point loading, the
    # original 3 mm mesh and no prescribed motion at the PCB support rims.
    _, size, segments = LEVELS[0]
    parts = []
    for key, path in solids(assembly, "trial"):
        part = component(key, path, settings["print"], size, segments)
        keep = sorted(
            i for i, name in enumerate(part.names) if not name.startswith("pcb")
        )
        free = np.setdiff1d(np.arange(len(part.names)), keep)
        k = part.stiffness
        k = k[np.ix_(keep, keep)] - k[np.ix_(keep, free)] @ np.linalg.solve(
            k[np.ix_(free, free)], k[np.ix_(free, keep)]
        )
        order = sorted(range(len(keep)), key=lambda i: part.names[keep[i]])
        parts.append(
            {
                "part": key,
                "order": 1,
                "version": "trial",
                "level": "coarse",
                "settings": settings,
                "names": [part.names[keep[i]] for i in order],
                "contacts": {"rim": {"stiffness": k[np.ix_(order, order)]}},
            }
        )
    records = read(REPO_ROOT / "verification/structural/response.csv")
    errors = []
    for ratio in settings["ratios"]:
        for row in fixture(
            *parts, "rim", ratio, foundation[str(ratio)]["compliance_mm_n"]
        ):
            (old,) = [
                float(r["mm_per_n"])
                for r in records
                if r["version"] == "trial"
                and r["level"] == "1"
                and r["ratio"] == str(ratio)
                and r["load"] == row["load"]
            ]
            errors.append(abs(row["total_mm_per_n"] - old))
    if not max(errors) < 1e-6:
        raise ValueError(f"whole-frame replay failed {errors}")
    return errors


def run(assembly, output):
    settings = validate(json.loads(DEFAULT.read_text()))
    coarse = support(settings, 1)
    errors = replay(settings, assembly, coarse)
    result = {
        "settings": settings,
        "base": BASE,
        "coarse_replay_errors_mm_n": errors,
        "frame_level": 3,
        "response": support(settings, 3),
    }
    with output.open("x") as stream:
        stream.write(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("assembly", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    opt = cli.parse_args()
    run(opt.assembly, opt.output)
