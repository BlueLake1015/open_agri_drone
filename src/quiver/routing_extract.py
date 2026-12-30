"""Extract the J8 positive path artwork and local CAN reference polygons from KiCad 9."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from quiver.battery_edge import SOURCE

NET = "Net-(J8-Pad1)"


def extract(path):
    import pcbnew as p

    if (
        sha256(path.read_bytes()).hexdigest()
        != json.loads((path.parents[1] / "board.json").read_text())["layout_sha256"]
    ):
        raise ValueError("unexpected revision")
    b = p.LoadBoard(str(path))
    layers = (p.F_Cu, p.In1_Cu, p.In2_Cu, p.B_Cu)

    def xy(v):
        return [n / 1e6 for n in v]

    def polygon(net, l):
        (zone,) = [z for z in b.Zones() if z.GetNetname() == net]
        fill = zone.GetFilledPolysList(l)
        if fill.OutlineCount() != 1 or fill.HoleCount(0) != 0:
            raise ValueError(f"unrecognized fill {net}")
        line = fill.COutline(0)
        return [xy(line.CPoint(i)) for i in range(line.PointCount())]

    holes = []
    pads = []
    for f in b.GetFootprints():
        for pad in f.Pads():
            if pad.GetNetname() != NET:
                continue
            if pad.GetShape() not in (
                p.PAD_SHAPE_CIRCLE,
                p.PAD_SHAPE_RECT,
            ) or pad.GetOrientationDegrees() not in (0, 90):
                raise ValueError("changed pad")
            size = xy(pad.GetSize())
            if pad.GetOrientationDegrees() == 90:
                size.reverse()
            pos = xy(pad.GetPosition())
            pads.append(
                {
                    "pos": pos,
                    "size": size,
                    "round": pad.GetShape() == p.PAD_SHAPE_CIRCLE,
                    "layers": [i for i, l in enumerate(layers) if pad.IsOnLayer(l)],
                }
            )
            if pad.GetAttribute() == p.PAD_ATTRIB_PTH:
                holes.append(
                    {
                        "pos": pos,
                        "diameter": xy(pad.GetDrillSize())[0],
                        "terminal": f.GetReference(),
                        "pin": pad.GetNumber(),
                    }
                )
    signals = []
    for t in b.GetTracks():
        if t.GetNetname() == NET:
            if not isinstance(t, p.PCB_VIA) or t.GetViaType() != p.VIATYPE_THROUGH:
                raise ValueError("unknown J8 conductor")
            pos = xy(t.GetPosition())
            pads.append(
                {
                    "pos": pos,
                    "size": [t.GetWidth(p.F_Cu) / 1e6] * 2,
                    "round": True,
                    "layers": [0, 1, 2, 3],
                }
            )
            holes.append(
                {
                    "pos": pos,
                    "diameter": t.GetDrillValue() / 1e6,
                    "terminal": "via",
                    "pin": "",
                }
            )
        if t.GetNetname() in (
            "/CAN_H",
            "/CAN_L",
            "GND",
            "Net-(PS1-R.C.)",
        ) and not isinstance(t, p.PCB_VIA):
            if isinstance(t, p.PCB_ARC):
                raise ValueError("expected straight segments")
            signals.append(
                [
                    t.GetNetname(),
                    t.GetLayerName(),
                    xy(t.GetStart()),
                    xy(t.GetEnd()),
                    t.GetWidth() / 1e6,
                ]
            )
    if len(holes) != 110 or len(pads) != 120:
        raise ValueError("unexpected J8 inventory")
    shape = p.SHAPE_POLY_SET()
    b.GetBoardPolygonOutlines(shape)
    if shape.OutlineCount() != 1:
        raise ValueError("unexpected board contour")
    line = shape.COutline(0)
    edge = [xy(line.CPoint(i)) for i in range(line.PointCount())]
    return {
        "polygons": [polygon(NET, l) for l in layers],
        "holes": holes,
        "pads": pads,
    }, {"ground": polygon("GND", p.In1_Cu), "signals": signals, "edge": edge}


def run(folder):
    for key in ("inset", "linked"):
        d = folder / key
        artwork, display = extract(d / "battery_pcb" / SOURCE.name)
        for file, data in [("power", artwork), ("display", display)]:
            (d / f"{file}.json").write_text(
                json.dumps(data, separators=(",", ":")) + "\n"
            )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    run(cli.parse_args().folder)
