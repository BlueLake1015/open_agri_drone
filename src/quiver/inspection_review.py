"""Generate traceable inspection forms and check returned measurements without authorizing release."""
import argparse
from collections import Counter
import csv
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from quiver.bom import REPO_ROOT
from quiver.drill_history import BOARD, locations
from quiver.inspection import generate
from quiver.network_review import read
from quiver.pcb_sourcing import battery_drills

FIELDS = ["minus_tol_mm", "plus_tol_mm", "basis", "measured_mm", "uncertainty_mm",
          "instrument", "reviewer", "date", "record"]
FINISHES = {"tin": ("1.02", "0.05"), "osp": ("1.04", "0.05")}


def connector_rows():
    layout = BOARD/"Front_PCB.kicad_pcb"
    digest = sha256(layout.read_bytes()).hexdigest()
    reference, = [r for r in read(REPO_ROOT/"verification/board-proofs.csv") if r["id"] == "3320"]
    if digest != reference["layout_sha256"] or not all(
            r["nominal_grid_match"] for r in battery_drills(layout.read_text())):
        raise ValueError("review battery PCB revision first")
    counts = Counter()
    for (x, y), (ref, pin, drill) in sorted(locations(layout.read_text()).items()):
        counts[ref, pin] += 1
        yield dict(id="3320", copy="1", export=layout.name, export_sha256=digest,
                   feature_id=f"{ref}-{pin}-{counts[ref,pin]:02}", feature="finished PTH diameter",
                   nominal_mm="", drawing_x_mm=str(x), drawing_y_mm=str(y), cad_drill_mm=str(drill))
    if len(counts) != 12 or set(counts.values()) != {10}:
        raise ValueError("unexpected six-contact pattern")


def template(geometry):
    # Recreate identities and digests, independently of any filled-in CSV.
    with TemporaryDirectory() as work:
        tmp = Path(work)
        for name in ("parts.csv", "circles.csv"):
            shutil.copyfile(geometry/name, tmp/name)
        for row in read(tmp/"parts.csv"):
            name = row["file"]
            if Path(name).name != name or Path(name).suffix not in (".stl", ".dxf"):
                raise ValueError("invalid geometry export")
            shutil.copyfile(geometry/name, tmp/name)
        generate(tmp)
        rows = read(tmp/"inspection.csv")
    if rows != read(geometry/"inspection.csv"):
        raise ValueError("changed reference sheet or geometry files")
    for row in rows:
        row.pop("status")
        row["cad_drill_mm"] = ""
    return [{**r, **dict.fromkeys(FIELDS, "")} for r in [*rows, *connector_rows()]]


def number(value):
    x = Decimal(value)
    if not x.is_finite() or x < 0:
        raise ValueError("expected finite nonnegative dimension")
    return x


def evaluate(row, finish):
    """Test the entire measurement interval. Unknown limits never become zero tolerance."""
    pcb = row["id"] == "3320"
    if pcb:
        if row["minus_tol_mm"] or row["plus_tol_mm"]:
            raise ValueError("finished-hole limits come only from the selected finish")
        if finish not in FINISHES:
            return "finish pending"
        size, tol = map(number, FINISHES[finish])
        minus = plus = tol
    else:
        if not row["minus_tol_mm"] or not row["plus_tol_mm"]:
            return "limits pending"
        size, minus, plus = map(number, (row["nominal_mm"], row["minus_tol_mm"], row["plus_tol_mm"]))
    if size <= minus:
        raise ValueError("nonpositive lower dimension")
    if not row["measured_mm"] or not row["uncertainty_mm"]:
        return "measurement pending"
    value, uncertainty = map(number, (row["measured_mm"], row["uncertainty_mm"]))
    lo, hi = size-minus, size+plus
    if value+uncertainty < lo or value-uncertainty > hi:
        return "outside"
    if value-uncertainty < lo or value+uncertainty > hi:
        return "boundary review"
    if not all(row[k].strip() for k in ("basis", "instrument", "reviewer", "date", "record")):
        return "traceability pending"
    return "within recorded limits"


def review(reference, returned, finish):
    result = []
    for expected, row in zip(reference, returned, strict=True):
        if (row.keys() != expected.keys() or any(v is None for v in row.values())
                or any(row[k] != expected[k] for k in expected if k not in FIELDS)):
            raise ValueError("changed inspection identity, nominal, order or export")
        result.append(dict(id=row["id"], copy=row["copy"], feature_id=row["feature_id"],
                           finding=evaluate(row, finish)))
    if not result:
        raise ValueError("missing inspection records")
    return result


def map_svg(rows):
    marks = ['<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="330" viewBox="0 0 1000 330">',
             '<rect width="1000" height="330" fill="#f3f6fa"/>',
             '<g font-family="sans-serif" fill="#122842">',
             '<text x="40" y="38" font-size="21">3320  /  Finished hole inspection   ·   HOLD</text>',
             '<text x="40" y="64">Plot datum in mm   ·   +X right, +Y up   ·   markers identify sites only</text>']
    for row in rows:
        ref, pin, index = row["feature_id"].split("-")
        x, y = 500+13*float(row["drawing_x_mm"]), 108-13*(float(row["drawing_y_mm"])+27.7)
        if index == "01":
            marks.append(f'<text x="{x+19.5}" y="87" text-anchor="middle" font-size="13">{ref} {pin}</text>')
        color = "#006750" if ref == "J9" else "#115ba1"
        marks.append(f'<circle cx="{x}" cy="{y}" r="12" fill="{color}"/>')
        marks.append(f'<text x="{x}" y="{y+4}" text-anchor="middle" fill="white" font-size="11">{index}</text>')
    marks += ['<text x="40" y="290">Use the reference, contact and site number to locate the worksheet row.</text>',
              '<text x="40" y="312">The nominal CAD drill is separate from the finished hole measurement.</text></g></svg>']
    return "\n".join(marks)+"\n"


def write(path, rows):
    with path.open("x", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("geometry", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--returned", type=Path)
    cli.add_argument("--finish", choices=FINISHES)
    args = cli.parse_args()
    base = template(args.geometry)
    data = read(args.returned) if args.returned else base
    findings = review(base, data, args.finish)
    args.output.mkdir(parents=True)
    write(args.output/"worksheet.csv", data)
    write(args.output/"findings.csv", findings)
    (args.output/"holes.svg").write_text(map_svg(list(connector_rows())))
    summary = dict(status="HOLD", finish=args.finish, counts=Counter(r["finding"] for r in findings))
    (args.output/"summary.json").write_text(json.dumps(summary, indent=2)+"\n")
    print(summary)
