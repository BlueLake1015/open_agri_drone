"""Generate nominal, dimensioned review sheets from the checked 2D DXFs."""
from __future__ import annotations

from collections import Counter
import csv
from html import escape
from pathlib import Path

import ezdxf
from ezdxf import bbox
from ezdxf.path import make_path


def sheet(source, target, row):
    drawing = ezdxf.readfile(source)
    entities = list(drawing.modelspace())
    if drawing.units != ezdxf.units.MM or not entities:
        raise ValueError(f"{source}: expected a millimetre drawing")
    bounds = bbox.extents(entities)
    w, h = bounds.size.x, bounds.size.y
    if (abs(w - float(row["x_mm"])) > 0.001 or abs(h - float(row["y_mm"])) > 0.001
            or min(w, h) <= 0):
        raise ValueError("review sheet and DXF extents differ")
    scale = min(620 / w, 600 / h)
    x0, y0 = 410 - w * scale / 2, 450 + h * scale / 2

    def xy(v):
        return x0 + (v.x - bounds.extmin.x) * scale, y0 - (v.y - bounds.extmin.y) * scale

    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1160" height="880" viewBox="0 0 1160 880">',
           '<rect width="100%" height="100%" fill="white"/>',
           '<g font-family="sans-serif" fill="#193246">',
           '<text x="54" y="52" font-size="16" letter-spacing="3">QUIVER PT3 / NOMINAL REVIEW</text>',
           f'<text x="54" y="92" font-size="26">{escape(source.stem.replace("_", " "))}</text>',
           '<path d="M54 112 H1106 M790 140 V790 M54 808 H1106" stroke="#aabdbd"/>',
           '<g fill="none" stroke="#193246" stroke-width="1.25">']
    holes = []
    for entity in entities:
        if entity.dxftype() == "CIRCLE":
            v = entity.dxf.center
            x, y = xy(v)
            radius = entity.dxf.radius
            holes.append((round(radius * 2, 6), round(v.x, 6), round(v.y, 6)))
            svg.append(f'<circle cx="{x:.4f}" cy="{y:.4f}" r="{scale*radius:.4f}" stroke="#047969"/>')
        elif entity.dxftype() in {"ARC", "LINE"}:
            points = " ".join("%.4f,%.4f" % xy(v) for v in make_path(entity).flattening(0.01))
            svg.append(f'<polyline points="{points}"/>')
        else:
            raise ValueError(f"unsupported DXF element {entity.dxftype()}")
    x1, y1 = xy(bounds.extmax)
    svg.extend(['</g><g stroke="#537178" fill="none">',
                f'<path d="M{x0} {y1-6} V{y1-26} M{x1} {y1-6} V{y1-26} M{x0} {y1-18} H{x1}"/>',
                f'<path d="M{x0-6} {y1} H{x0-26} M{x0-6} {y0} H{x0-26} M{x0-18} {y1} V{y0}"/>',
                '</g><g text-anchor="middle" font-size="16">',
                f'<text x="410" y="{y1-26}">{w:.3f}</text>',
                f'<text transform="translate({x0-27} 450) rotate(-90)">{h:.3f}</text>',
                '</g><g font-size="18">'])
    counts = sorted(Counter(d for d, _, _ in holes).items())
    notes = [f"Stock   {row['material']}", f"Thickness   {row['z_mm']} mm",
             f"Quantity   {row['qty']}", "", "Circular features", ""]
    notes.extend(f"Ø {dia:g} mm   ×   {count}" for dia, count in counts[:11])
    if len(counts) > 11:
        notes.append("See full circle schedule")
    for n, line in enumerate(notes):
        svg.append(f'<text x="816" y="{172 + 32*n}">{escape(line)}</text>')
    svg.extend(['</g><text x="54" y="846" font-size="16">Dimensions in mm · Do not scale · '
                'Check tolerances, material and finish before fabrication</text>', '</g></svg>'])
    target.write_text("\n".join(svg) + "\n", encoding="utf-8")
    return sorted(holes)


def generate(directory: Path):
    with (directory / "parts.csv").open(newline="", encoding="utf-8") as stream:
        parts = [row for row in csv.DictReader(stream) if row["file"].endswith(".dxf")]
    with (directory / "circles.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["id", "dxf", "diameter_mm", "dxf_x_mm", "dxf_y_mm"])
        for row in parts:
            source = directory / row["file"]
            if source.parent != directory:
                raise ValueError("plate drawing outside geometry folder")
            circles = sheet(source, source.with_suffix(".svg"), row)
            writer.writerows([row["id"], source.name, *c] for c in circles)
