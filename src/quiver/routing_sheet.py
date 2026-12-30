"""Four copper sheets with equipotential drill rims and ideal barrel resistors on the J8 net."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy import sparse

from quiver.bay_nonlinear import factor
from quiver.board_fit import write_csv


def raster(data, pitch):
    from matplotlib.path import Path as Polygon

    if not 0.05 <= pitch <= 0.25:
        raise ValueError("use a 0.05 to 0.25 mm grid")
    x = np.arange(102 + pitch / 2, 145, pitch)
    y = np.arange(115 + pitch / 2, 151, pitch)
    pts = np.stack(np.meshgrid(x, y), axis=-1).reshape(-1, 2)
    sheets = np.stack(
        [
            Polygon(poly).contains_points(pts).reshape(len(y), len(x))
            for poly in data["polygons"]
        ]
    )

    def local(pos, w, h):
        i, j = pos
        a, b = np.searchsorted(x, [i - w, i + w])
        c, d = np.searchsorted(y, [j - h, j + h])
        return (slice(c, d), slice(a, b)), (x[None, a:b] - i) ** 2 + (
            y[c:d, None] - j
        ) ** 2

    for pad in data["pads"]:
        w, h = np.array(pad["size"]) / 2
        sl, sq = local(pad["pos"], w, h)
        for k in pad["layers"]:
            sheets[(k, *sl)] |= (sq < w * w) if pad["round"] else True
    # Link every rim through a single node per sheet. Interior disc cells
    # collapse to that node, so they have no in-plane drop or area weight.
    ids = np.where(sheets, -2, -1)
    n = len(data["holes"])
    for j, hole in enumerate(data["holes"]):
        r = hole["diameter"] / 2
        sl, sq = local(hole["pos"], r, r)
        disk = sq < r * r
        if not disk.any():
            raise ValueError("unresolved drill")
        for k in range(4):
            region = ids[(k, *sl)]
            if not (region[disk] == -2).all():
                raise ValueError("overlapping or unconnected drill")
            region[disk] = k * n + j
    free = ids == -2
    ids[free] = np.arange(free.sum()) + 4 * n
    return ids


def network(ids, diameters, plating_um):
    n = len(diameters)
    if ids.shape[0] != 4 or not 0 < plating_um < 100:
        raise ValueError("invalid sheet stack")
    left = []
    right = []
    weights = []
    for axis in (1, 2):
        a, b = np.moveaxis(ids, axis, 0)[:-1], np.moveaxis(ids, axis, 0)[1:]
        mask = (a >= 0) & (b >= 0) & (a != b)
        left.append(a[mask])
        right.append(b[mask])
        weights.append(np.ones(mask.sum()))
    # Unit sheet resistance. Conductances are relative to one 35 um square.
    # Layer centers are separated by the intervening dielectric plus 35 um.
    for k, gap in enumerate((0.135, 1.275, 0.135)):
        left.append(np.arange(n) + k * n)
        right.append(left[-1] + n)
        weights.append(np.pi * np.asarray(diameters) * plating_um / (gap * 35))
    a, b, w = map(np.concatenate, (left, right, weights))
    matrix = sparse.coo_matrix((-w, (a, b)), shape=(ids.max() + 1,) * 2).tocsr()
    matrix = matrix + matrix.T
    return matrix + sparse.diags(-np.asarray(matrix.sum(axis=1)).ravel())


def solve(matrix, source, sink):
    source = np.asarray(source)
    sink = np.asarray(sink)
    fixed = np.r_[source, sink]
    if not len(source) or not len(sink) or len(set(fixed)) != len(fixed):
        raise ValueError("invalid terminals")
    movable = np.ones(matrix.shape[0], bool)
    movable[fixed] = False
    v = np.zeros(len(movable))
    v[source] = 1
    sub = matrix[movable][:, movable]
    rhs = -(matrix @ v)[movable]
    if sub.shape[0]:
        v[movable] = (
            factor(sub)(rhs)
            if sub.shape[0] > 10000
            else sparse.linalg.spsolve(sub, rhs)
        )
    currents = matrix @ v
    total = currents[source].sum()
    error = max(
        abs(currents[movable]).max(initial=0), abs(currents[sink].sum() + total)
    )
    if (
        not np.isfinite(v).all()
        or total <= 0
        or v.max() > 1 + 1e-8
        or v.min() < -1e-8
        or error > 1e-7
    ):
        raise ValueError("unbalanced sheet solution")
    return 1 / total, error, currents / total, v


def run(folder, out, pitch, plating):
    rows = []
    for key in ("inset", "linked"):
        data = json.loads((folder / key / "power.json").read_text())
        holes = data["holes"]
        ids = raster(data, pitch)
        matrix = network(ids, [h["diameter"] for h in holes], plating)
        print(key, pitch, matrix.shape, flush=True)
        for mode, planes in (("all", range(4)), ("front", [0])):

            def contacts(name, holes=holes, planes=planes):
                return [
                    k * len(holes) + j
                    for k in planes
                    for j, h in enumerate(holes)
                    if h["terminal"] == name
                ]

            source, sink = contacts("J8"), contacts("J9")
            r, error, current, v = solve(matrix, source, sink)
            ring = current[: 4 * len(holes)].reshape(4, -1).sum(axis=0)
            shares = [
                -sum(
                    ring[j]
                    for j, h in enumerate(holes)
                    if h["terminal"] == "J9" and h["pin"] == f"P{k}"
                )
                for k in range(1, 6)
            ]
            if abs(sum(shares) - 1) > 1e-7 or min(shares) < 0:
                raise ValueError("lost column current")
            rows.append(
                dict(
                    variant=key,
                    pitch_mm=pitch,
                    plating_um=plating,
                    terminals=mode,
                    nodes=len(v),
                    balance=error,
                    squares=r,
                    **{f"P{k + 1}_fraction": s for k, s in enumerate(shares)},
                )
            )
            print(rows[-1], flush=True)
        del matrix, ids
    write_csv(out, rows)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("out", type=Path)
    cli.add_argument("--pitch", type=float, required=True)
    cli.add_argument("--plating", type=float, default=20)
    a = cli.parse_args()
    run(a.folder, a.out, a.pitch, a.plating)
