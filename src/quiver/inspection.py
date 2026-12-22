"""Generate blank, per-copy dimensional worksheets from checked review exports."""
import csv
from hashlib import sha256
from pathlib import Path


def generate(folder):
    def read(name):
        with (folder / name).open(newline="", encoding="utf-8") as stream:
            return list(csv.DictReader(stream))

    parts, holes = read("parts.csv"), read("circles.csv")
    ids = {p["id"]: p["file"] for p in parts}
    if not parts or len(ids) != len(parts) or any(ids.get(h["id"]) != h["dxf"] for h in holes):
        raise ValueError("missing, repeated or inconsistent drawing reference")
    records = []
    for part in parts:
        name = part["file"]
        if Path(name).name != name or Path(name).suffix not in (".dxf", ".stl") or int(part["qty"]) < 1:
            raise ValueError("invalid part export")
        digest = sha256((folder / name).read_bytes()).hexdigest()
        features = [(f"{axis} extent", part[f"{axis}_mm"], "", "") for axis in "xyz"]
        for hole in holes:
            if hole["id"] == part["id"]:
                features.append(("DXF circle", hole["diameter_mm"], hole["dxf_x_mm"], hole["dxf_y_mm"]))
        for copy in range(1, int(part["qty"])+1):
            for n, feature in enumerate(features, 1):
                records.append([part["id"], copy, name, digest, n, *feature, "", "", "", "", "", "unreviewed"])
    with (folder / "inspection.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["id", "copy", "export", "export_sha256", "feature_id", "feature",
                         "nominal_mm", "drawing_x_mm", "drawing_y_mm", "minus_tol_mm", "plus_tol_mm",
                         "measured_mm", "instrument", "reviewer", "status"])
        writer.writerows(records)
    return len(records)
