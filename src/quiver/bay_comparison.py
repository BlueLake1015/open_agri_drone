"""Recompute the PT3 fastener and mesh comparisons from reduced print matrices."""

import argparse
import json
from itertools import product
from pathlib import Path

import numpy as np

from quiver.bay_refinement import LEVELS, PARTS, fixture
from quiver.bay_support import BASE
from quiver.board_fit import write_csv
from quiver.bom import REPO_ROOT
from quiver.network_review import read
from quiver.structural import DEFAULT, validate

DATA = REPO_ROOT / "verification/quadratic"
VERSIONS = ("original", "trial", "reinforced", "ribbed")
CONTACTS = ("rim", "wall")


def collect(directory, support):
    records = []
    for version, level, key, order in product(VERSIONS, LEVELS, PARTS, (1, 2)):
        path = directory / version / level / f"{key}-p{order}.json"
        data = json.loads(path.read_text())
        if (data["version"], data["level"], data["part"], data["order"]) != (
            version,
            level,
            key,
            order,
        ):
            raise ValueError(f"{path} has inconsistent model identity")
        records.append(data)
    return {
        "status": "HOLD",
        "frame": json.loads(support.read_text()),
        "parts": records,
    }


def check_part(part):
    count = 8 if part["part"] == "2312" else 5
    if (
        len(part["names"]) != count
        or len(set(part["names"])) != count
        or not 0 <= part["residual_n"] < 1e-6
        or not abs(part["volume_error"]) < 0.005
        or part["mesh"] != list(LEVELS[part["level"]])
        or part["nodes"] <= 0
        or part["elements"] <= 0
    ):
        raise ValueError("invalid mesh or reduction")
    for contact in CONTACTS:
        reduction = part["contacts"][contact]
        k = np.asarray(reduction["stiffness"])
        xy = np.asarray(reduction["xy"])
        rigid = np.column_stack((np.ones(count), xy / 150))
        if (
            k.shape != (count, count)
            or xy.shape != (count, 2)
            or not np.isfinite(k).all()
            or not np.allclose(k, k.T, atol=1e-7)
            or not np.allclose(k @ rigid, 0, atol=1e-6)
            or not np.linalg.eigvalsh(k)[3] > 0
        ):
            raise ValueError("invalid reduced stiffness")


def calculate(data):
    frame = data["frame"]
    settings = validate(frame["settings"])
    if (
        data["status"] != "HOLD"
        or settings != json.loads(DEFAULT.read_text())
        or frame["base"] != BASE
        or frame["frame_level"] != 3
        or len(frame["coarse_replay_errors_mm_n"]) != 6
        or not all(0 <= v < 1e-6 for v in frame["coarse_replay_errors_mm_n"])
    ):
        raise ValueError("unexpected frame or replay data")
    index = {}
    meshes = []
    sources = {}
    for p in data["parts"]:
        check_part(p)
        key = (p["version"], p["level"], p["part"], p["order"])
        source = (p["version"], p["part"])
        if (
            key in index
            or p["settings"] != settings
            or sources.setdefault(source, p["sha256"]) != p["sha256"]
        ):
            raise ValueError("duplicate or inconsistent solver input")
        index[key] = p
        meshes.append(
            {
                k: p[k]
                for k in (
                    "version",
                    "part",
                    "level",
                    "order",
                    "nodes",
                    "elements",
                    "volume_error",
                    "residual_n",
                    "sha256",
                )
            }
        )
    if set(index) != set(product(VERSIONS, LEVELS, PARTS, (1, 2))):
        raise ValueError("incomplete refinement set")
    for version, key in product(VERSIONS, PARTS):
        for level in LEVELS:
            a, b = (index[version, level, key, i] for i in (1, 2))
            if (
                a["elements"] != b["elements"]
                or a["nodes"] >= b["nodes"]
                or a["names"] != b["names"]
            ):
                raise ValueError("inconsistent element pair")
            for contact in CONTACTS:
                if not np.allclose(
                    a["contacts"][contact]["xy"],
                    b["contacts"][contact]["xy"],
                    atol=1e-8,
                    rtol=0,
                ):
                    raise ValueError("contact moved between element orders")
        n = {l: index[version, l, key, 1]["elements"] for l in LEVELS}
        if not (n["coarse"] < n["medium"] < n["fine"] and n["medium"] < n["holes"]):
            raise ValueError("unrefined mesh")
    if sources["reinforced", "2313"] != sources["ribbed", "2313"]:
        raise ValueError("rib study changed the cover")
    rows = []
    for version, level, contact, ratio in product(
        VERSIONS, LEVELS, CONTACTS, settings["ratios"]
    ):
        response = frame["response"][str(ratio)]
        c = np.array(response["compliance_mm_n"])
        if not (
            0 <= response["residual_n"] < 1e-6
            and np.allclose(c, c.T)
            and min(np.linalg.eigvalsh(c)) > 0
        ):
            raise ValueError("invalid frame compliance")
        for order in (1, 2):
            parts = [index[version, level, k, order] for k in PARTS]
            rows.extend(fixture(*parts, contact, ratio, c))
        # P1 is a subspace of P2 at fixed geometry and integrated load.
        if any(
            b["mm_per_n"] < a["mm_per_n"] - 1e-7 for a, b in zip(rows[-4:-2], rows[-2:])
        ):
            raise ValueError("quadratic compliance below linear result")
    return meshes, rows


def publish(data, folder):
    meshes, rows = calculate(data)
    folder.mkdir(parents=True)
    (folder / "matrices.json").write_text(
        json.dumps(data, separators=(",", ":"), allow_nan=False) + "\n"
    )
    write_csv(folder / "meshes.csv", meshes)
    write_csv(folder / "response.csv", rows)


def verify(folder):
    data = json.loads((folder / "matrices.json").read_text())
    meshes, rows = calculate(data)
    for name, expected in (("meshes", meshes), ("response", rows)):
        saved = read(folder / (name + ".csv"))
        for a, b in zip(saved, expected, strict=True):
            for k, value in b.items():
                if isinstance(value, str):
                    ok = a[k] == value
                else:
                    ok = np.isclose(float(a[k]), value, rtol=1e-7, atol=1e-8)
                if not ok:
                    raise ValueError(f"stale {name} field {k}")
    return rows


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--data", type=Path, default=DATA)
    cli.add_argument("--collect", type=Path)
    cli.add_argument("--support", type=Path)
    cli.add_argument("--html", type=Path)
    opt = cli.parse_args()
    if bool(opt.collect) != bool(opt.support):
        cli.error("--collect and --support must be supplied together")
    if opt.collect:
        publish(collect(opt.collect, opt.support), opt.data)
    rows = verify(opt.data)
    if opt.html:
        page = (REPO_ROOT / "profiles/bay-refinement.html.in").read_text()
        with opt.html.open("x") as stream:
            stream.write(
                page.replace(
                    "__FIXTURES__",
                    json.dumps(rows, allow_nan=False).replace("<", "\\u003c"),
                )
            )
    print(f"{len(rows)} static comparisons verified. HOLD.")
