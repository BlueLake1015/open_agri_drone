"""Measure both PCB trials with KiCad. Lengths omit vertical barrels and pad spreading."""

import argparse
import heapq
import json
import re
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from quiver.board_fit import write_csv
from quiver.bom import REPO_ROOT
from quiver.layout_trials import RAILS
from quiver.network_review import read


def paths(board, ref, fuse, cap):
    import pcbnew as p

    def pad(key, num):
        return board.FindFootprintByReference(key).FindPadByNumber(str(num))

    a, b, c = pad(ref, 6), pad(fuse, 1), pad(cap, 1)
    net = a.GetNetname()
    if (
        not net
        or any(x.GetNetname() != net for x in (b, c))
        or any(z.GetNetname() == net for z in board.Zones())
    ):
        raise ValueError("unrecognized rail")
    graph = defaultdict(list)
    for t in board.GetTracks():
        if t.GetNetname() != net:
            continue
        if isinstance(t, p.PCB_VIA):
            raise TypeError("review via conduction")
        x, y = tuple(t.GetStart()), tuple(t.GetEnd())
        if x == y:
            continue
        length = p.ToMM(t.GetLength())
        width = p.ToMM(t.GetWidth())
        for i, j in ((x, y), (y, x)):
            graph[i].append((j, length / width, t.GetLayerName()))
    for pin in (a, b, c):
        if pin.GetAttribute() == p.PAD_ATTRIB_PTH:
            center = tuple(pin.GetPosition())
            for pt in list(graph):
                if pt != center and pin.HitTest(p.VECTOR2I(*pt)):
                    graph[pt].append((center, 0, "pad"))
                    graph[center].append((pt, 0, "pad"))

    def route(target):
        todo = [(0, tuple(a.GetPosition()), ())]
        seen = set()
        while todo:
            cost, x, edges = heapq.heappop(todo)
            if x in seen:
                continue
            seen.add(x)
            if target.HitTest(p.VECTOR2I(*x)) and (
                not edges or target.IsOnLayer(board.GetLayerID(edges[-1][-1]))
            ):
                return set(edges)
            for y, s, layer in graph[x]:
                heapq.heappush(todo, (cost + s, y, edges + ((x, y, s, layer),)))
        raise ValueError(f"{ref} route missing")

    load, store = route(b), route(c)

    def squares(edges):
        return round(sum(e[2] for e in edges), 8)

    return {
        "ref": ref,
        "cap": cap,
        "fuse": fuse,
        "common_sq": squares(load & store),
        "fuse_sq": squares(load - store),
        "cap_sq": squares(store - load),
        "layers": " ".join(sorted({e[3] for e in load | store})),
    }


def pairs(board, key):
    import pcbnew as p

    nets = defaultdict(list)
    for t in board.GetTracks():
        nets[t.GetNetname()].append(t)

    def describe(net):
        tracks = nets[net]
        lengths = defaultdict(float)
        vias = 0
        for t in tracks:
            if isinstance(t, p.PCB_VIA):
                vias += 1
            else:
                lengths[t.GetLayerName()] += p.ToMM(t.GetLength())
        if not lengths:
            raise ValueError(f"unrouted {net}")
        return round(sum(lengths.values()), 6), vias, " ".join(sorted(lengths))

    for name in sorted(nets):
        if re.fullmatch(r"(ETH\d_\d[AB]|/USB_D)\+", name):
            other = name[:-1] + "-"
        elif re.fullmatch(r"/?CAN\d?_H", name):
            other = name[:-1] + "L"
        else:
            continue
        a, va, la = describe(name)
        b, vb, lb = describe(other)
        yield {
            "board": key,
            "plus": name,
            "minus": other,
            "plus_mm": a,
            "minus_mm": b,
            "plus_vias": va,
            "minus_vias": vb,
            "plus_layers": la,
            "minus_layers": lb,
            "delta_mm": round(a - b, 6),
            "scope": "total branching copper" if "CAN" in name else "planar copper",
        }


def extract(main, battery, out, *, battery_record=None):
    import pcbnew as p

    records = REPO_ROOT / "verification"
    boards = {}
    signals = []
    for key, path, proof in (
        ("3310", main, "digital/landing.json"),
        (
            "3320",
            battery,
            battery_record.resolve() if battery_record else "battery-edge/board.json",
        ),
    ):
        if (
            sha256(path.read_bytes()).hexdigest()
            != json.loads((records / proof).read_text())["layout_sha256"]
        ):
            raise ValueError("unexpected artwork")
        boards[key] = p.LoadBoard(str(path))
        signals.extend(pairs(boards[key], key))
    routes = [paths(boards["3310"], *r) for r in RAILS]

    def point(key, ref, num, net):
        pad = boards[key].FindFootprintByReference(ref).FindPadByNumber(num)
        if pad.GetNetname() != net:
            raise ValueError("pin identity changed")
        x, y = (p.ToMM(q) for q in pad.GetPosition())
        return (
            (round(x - 200, 6), round(150 - y, 6), 26.6)
            if key == "3310"
            else (round(x - 150, 6), round(-1 - y, 6), -11.8)
        )

    cables = []
    for row in read(records / "harness-pins.csv"):
        if row["id"] in ("HAR-0002", "HAR-0003"):
            a = point("3320", row["ref"], row["pin"], row["source_net"])
            b = point(
                "3310",
                row["destination"].split()[-1],
                row["contact"],
                row["destination_net"],
            )
            cables.append(
                {
                    "id": row["id"],
                    "wire": row["wire"],
                    "ax": a[0],
                    "ay": a[1],
                    "az": a[2],
                    "bx": b[0],
                    "by": b[1],
                    "bz": b[2],
                }
            )
    for ref, num, net in [
        ("JP5", "1", "GND"),
        ("JP5", "2", "Net-(JP5-B)"),
        ("R8", "1", "Net-(JP5-B)"),
        ("R8", "2", "Net-(IC1-SDO)"),
    ]:
        point("3310", ref, num, net)
    from quiver.board_spacing import MOVES

    pads = []
    for ref in sorted(MOVES):
        f = boards["3310"].FindFootprintByReference(ref)
        for pad in f.Pads():
            if (
                pad.GetAttribute() != p.PAD_ATTRIB_SMD
                or pad.GetShape() != p.PAD_SHAPE_RECT
            ):
                raise ValueError("review nonrectangular pad")
            x, y = p.ToMM(pad.GetPosition() - f.GetPosition())
            w, h = p.ToMM(pad.GetSize())
            pads.append(
                {
                    "ref": ref,
                    "number": pad.GetNumber(),
                    "x_mm": x,
                    "y_mm": -y,
                    "width_mm": w,
                    "height_mm": h,
                    "angle_deg": pad.GetOrientationDegrees(),
                }
            )
    out.mkdir(parents=True)
    write_csv(out / "pads.csv", pads)
    for filename, rows in [
        ("paths", routes),
        ("signals", signals),
        ("endpoints", cables),
    ]:
        write_csv(out / (filename + ".csv"), rows)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("main", "battery", "out"):
        cli.add_argument(name, type=Path)
    opt = cli.parse_args()
    extract(opt.main, opt.battery, opt.out)
