"""Verify the stored unit-load study and render a self-contained comparison."""

import argparse
import json
from hashlib import sha256
from itertools import pairwise, product
from math import isclose, isfinite, pi
from pathlib import Path

from quiver.bom import REPO_ROOT
from quiver.network_review import read
from quiver.structural import DEFAULT, LEVELS, validate
from quiver.substrate_study import poses

DATA = REPO_ROOT / "verification/structural"
VERSIONS = ("original", "bay", "trial", "reinforced")
LOADS = ("arms", "FR", "floor", "tab", "J9", "J10")
PARTS = ("1111", "1112", "1113", "2312", "2313", "3320")


def index(rows, columns, keys):
    result = {tuple(r[k] for k in columns): r for r in rows}
    if len(result) != len(rows) or set(result) != set(keys):
        raise ValueError(f"incomplete or duplicate {columns} records")
    return result


def verify(folder):
    manifest = json.loads((folder / "inputs.json").read_text())
    settings = validate(manifest["settings"])
    if (
        manifest["status"] != "HOLD"
        or settings != json.loads(DEFAULT.read_text())
        or manifest["levels"] != list(map(list, LEVELS))
        or manifest["axes_sha256"]
        != sha256(
            (REPO_ROOT / "verification/offline/axes.csv").read_bytes()
        ).hexdigest()
    ):
        raise ValueError("unrecognized fixture inputs")
    d = {
        name: read(folder / (name + ".csv"))
        for name in ("response", "stress", "modes", "poses", "meshes", "links")
    }
    levels = ("1", "2", "3")
    ratios = list(map(str, settings["ratios"]))
    base = ["level", "version", "ratio"]
    cases = [*base, "load"]
    records = index(d["response"], cases, product(levels, VERSIONS, ratios, LOADS))
    index(d["modes"], base, product(levels, VERSIONS, ratios))
    index(d["stress"], [*cases, "part"], product(levels, VERSIONS, ["1"], LOADS, PARTS))
    for r in d["response"]:
        if not (
            0 <= float(r["force_error"]) < 1e-4 and 0 <= float(r["heat_error"]) < 1e-4
        ):
            raise ValueError("unbalanced response")
        for field in ("mm_per_n", "k_per_w"):
            if not 0 < float(r[field]) < float("inf"):
                raise ValueError("invalid load response")
    for r in d["modes"]:
        a, b, c = [float(r["hz" + str(i)]) for i in range(1, 4)]
        if not (0 < a <= b <= c < float("inf") and 0 <= float(r["residual"]) < 1e-4):
            raise ValueError("invalid modal solution")
    for r in d["stress"]:
        values = [float(r[k]) for k in ("rms_mpa", "p3_mpa", "p5_mpa", "peak_mpa")]
        if (
            not all(map(isfinite, values))
            or min(values) < 0
            or values != sorted(values)
        ):
            raise ValueError("inconsistent stress means")
    meshes = {(r["version"], r["part"]) for r in d["meshes"]}
    if len(meshes) != 11:
        raise ValueError("unexpected set of parts")
    by_mesh = index(
        d["meshes"],
        ["level", "version", "part"],
        ((level, version, part) for level in levels for version, part in meshes),
    )
    for version, part in meshes:
        counts = [int(by_mesh[level, version, part]["elements"]) for level in levels]
        if not counts[0] < counts[1] < counts[2]:
            raise ValueError("mesh did not refine")
    if len(d["meshes"]) != 33 or any(
        not abs(float(r["relative_volume_error"])) < 0.005 for r in d["meshes"]
    ):
        raise ValueError("check mesh volumes")
    members = read(folder / "members.csv")
    names = {r["member"] for r in members}
    if len(names) != 19:
        raise ValueError("unexpected member set")
    by_member = index(
        members, [*cases, "member"], product(levels, VERSIONS, ["1"], LOADS, names)
    )
    # A cantilever carrying a known end force has a known base moment,
    # independent of motion of the rigid attachment plane.
    inertia = pi * (15**4 - 14**4) / 4
    for level, version, load in product(levels, VERSIONS, ["arms", "FR"]):
        for corner in ("BL", "BR", "FL", "FR"):
            r = by_member[level, version, "1", load, "arm" + corner]
            force = 0.25 if load == "arms" else float(corner == "FR")
            if not isclose(
                float(r["peak_normal_mpa"]), force * 360 * 15 / inertia, abs_tol=1e-7
            ):
                raise ValueError("arm end moment mismatch")
    links = d.pop("links")
    supports = []
    for case in product(levels, VERSIONS, ["1"], LOADS):
        group = [r for r in links if tuple(r[k] for k in cases) == case]
        feet = [r for r in group if r["second"] == "ground"]
        if (
            len(group) != 124
            or len(feet) != 4
            or len({(r["first"], r["second"]) for r in group}) != 124
        ):
            raise ValueError("incomplete joint set")
        for field in ("transfer_n", "transfer_w"):
            values = [float(r[field]) for r in group]
            if not all(map(isfinite, values)) or not isclose(
                max(map(abs, values)), float(records[case]["peak_" + field])
            ):
                raise ValueError("peak transfer mismatch")
            if not abs(sum(float(r[field]) for r in feet) - 1) < 1e-4:
                raise ValueError("support imbalance")
        supports.extend(feet)
    d["supports"] = supports
    if len(links) != len(supports) * 31:
        raise ValueError("unexpected link cases")
    for case in product(levels, VERSIONS, LOADS):
        level, version, load = case
        for field in ("mm_per_n", "k_per_w"):
            values = [float(records[level, version, k, load][field]) for k in ratios]
            if any(y > x * 1.00001 for x, y in pairwise(values)):
                raise ValueError("response increases with joint stiffness")
    grid = [
        tuple(float(r[k]) for k in ("x_mm", "y_mm", "z_mm", "yaw_deg"))
        for r in d["poses"]
    ]
    if grid != list(poses()):
        raise ValueError("pose grid changed")
    for r in d["poses"]:
        gap, volume = (float(r[k]) for k in ("plug_gap_mm", "overlap_mm3"))
        if not (isfinite(gap + volume) and min(gap, volume) == 0):
            raise ValueError("inconsistent proximity")
    return d


def render(folder):
    data = json.dumps(verify(folder), separators=(",", ":"), allow_nan=False).replace(
        "<", "\\u003c"
    )
    return (
        (REPO_ROOT / "profiles/structural.html.in")
        .read_text()
        .replace("__RESULTS__", data)
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--data", type=Path, default=DATA)
    cli.add_argument("--output", type=Path)
    opt = cli.parse_args()
    page = render(opt.data)
    if opt.output:
        with opt.output.open("x") as stream:
            stream.write(page)
    print("Verified structural comparison. HOLD.")
