"""Bundle the nine reconstructed models and independent adapter for offline CAD review."""

import argparse
import json
import shutil
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from build123d import import_brep, import_step

from quiver.adapter_recipe import recipe_editor
from quiver.bom import REPO_ROOT
from quiver.desk import package
from quiver.feature_stock import (
    KEYS,
    check_cylinders,
    editor,
    parse,
    pattern_digest,
    volume,
)
from quiver.offline import FOLDER, load
from quiver.part_review import single_body


def verify(key, stock, parts, expected):
    spec = load(stock / (key + ".json"))
    if (
        spec["part"] != key
        or pattern_digest(spec) != expected["pattern_sha256"]
        or sha256((stock / (key + ".brep")).read_bytes()).hexdigest()
        != spec["stock_sha256"]
    ):
        raise ValueError(f"{key} changed source")
    targets = [parse(row) for row in spec["bores"].values()]
    result = {}
    for ext, reader in (("brep", import_brep), ("step", import_step)):
        solid = single_body(reader(parts / f"{key}.{ext}"))
        check_cylinders(solid, targets)
        result[ext] = volume(solid)
    if (
        abs(result["brep"] - expected["volume_mm3"]) > 0.02
        or abs(result["step"] / result["brep"] - 1) > 0.0001
    ):
        raise ValueError(f"{key} volume changed")
    return result


def create(stock, parts, adapter, dest):
    with TemporaryDirectory() as work:
        root = Path(work) / "review"
        for sub in ("stock", "parts", "adapter", "adapter/stock"):
            (root / sub).mkdir(parents=True)
        inventory = {r["part"]: r for r in load(FOLDER / "stock.json")}
        record = {}
        for key in KEYS:
            record[key] = verify(key, stock, parts, inventory[key])
            for sub, folder, exts in (
                ("stock", stock, ("json", "brep")),
                ("parts", parts, ("step", "brep")),
            ):
                for ext in exts:
                    filename = f"{key}.{ext}"
                    shutil.copyfile(folder / filename, root / sub / filename)
        editor(stock, root / "hole-editor.html")
        actual = load(FOLDER / "adapter.json")
        if (
            sha256((adapter / "recipe.json").read_bytes()).hexdigest()
            != actual["recipe_sha256"]
        ):
            raise ValueError("adapter recipe changed")
        record["adapter"] = verify(
            "2311",
            adapter / "stock",
            adapter,
            dict(actual, pattern_sha256=inventory["2311"]["pattern_sha256"]),
        )
        for filename in (
            "recipe.json",
            "stock/2311.json",
            "stock/2311.brep",
            "2311.step",
            "2311.brep",
            "review.json",
        ):
            shutil.copyfile(adapter / filename, root / "adapter" / filename)
        recipe_editor(adapter / "recipe.json", root / "adapter" / "adapter.html")
        (root / "volumes-mm3.json").write_text(
            json.dumps(record, indent=2, allow_nan=False) + "\n"
        )
        shutil.copyfile(REPO_ROOT / "LICENSE", root / "LICENSE")
        (root / "README.md").write_text("""# PT3 CAD review

**HOLD for manufacture and operation.** All dimensions are local millimetres.
The source is Arrow Quiver PT3 at commit 0369b57 with local changes.
The nine STEP and BREP bodies in parts are separate reconstructed prints.
The set includes both GNSS options. The main mount excludes embedded hardware.

Open hole-editor.html to edit individual cylindrical features. Keep the matching
stock folder. The adapter folder contains a separate fully parameterized 2311
design trial. Open adapter/adapter.html to change its geometry. Its root blends
differ from the original. Do not mix the two 2311 designs or their blanks.

Use the matching source checkout and verification/OFFLINE.md for the CAD commands
and assembly checks. No manufacturing or aircraft qualification is provided.
""")
        files = sorted(p for p in root.rglob("*") if p.is_file())
        (root / "SHA256SUMS").write_text(
            "".join(
                f"{sha256(p.read_bytes()).hexdigest()}  {p.relative_to(root)}\n"
                for p in files
            )
        )
        package(root, dest)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("stock", "parts", "adapter"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--output", type=Path, required=True)
    opt = cli.parse_args()
    create(opt.stock, opt.parts, opt.adapter, opt.output)
