"""Create independent PT3 design profiles and export their review files."""
from __future__ import annotations

import argparse
import csv
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import yaml

from quiver.bom import Bom, BomError, Item, REPO_ROOT, Supplier, load_bom
from quiver.bom.render import render_csv
from quiver.design import FRAME_BEAMS, FRAME_PLATES, SPACERS, Design, Stock, use_design
from quiver.gps import DEFAULT_PRIMARY_GPS, PRIMARY_GPS_OPTIONS, validate_primary_gps

PROFILES = REPO_ROOT / "profiles"
OUTPUT = REPO_ROOT / "build/variants"
SKETCH_PLATES = FRAME_PLATES | {"3324": 5}
MATERIALS = {"laser-cut", "cut-to-length", "3d-print", "harness"}
BORE_PARTS = {"2111", "2131", "2211", "2313", "2321", "2311", "2312", "2331", "2333", "2341", "2411", "2412"}
RELIEF_PARTS = {"2211", "2312", "2313", "2321", "2331", "2333", "2411", "2412"}
PARAMETRIC = {"1310", "1320", "1350", "1412"}
MECHANICAL = {"1330", "1340", "1411", "2112", "2420", "2430"}
BOARD_MODELS = REPO_ROOT / "src/quiver/equipment/pcb/steps/vendor"


class ProfileLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        result = super().construct_mapping(node, deep)
        if len(result) != len(node.value):
            raise ValueError(f"duplicate YAML key near line {node.start_mark.line + 1}")
        return result


def fields(data, keys, context):
    if not isinstance(data, dict):
        raise ValueError(f"{context} must be a mapping")
    for key in data:
        if key not in keys:
            raise ValueError(f"{context}: unknown or inactive key {key!r} (quote part IDs)")
    return data


def text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be non-empty text")
    return value.strip()


def profile_path(name):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", name):
        raise ValueError("use a lowercase profile name with letters, digits, underscores or hyphens")
    return PROFILES / name


def create(name, gps):
    validate_primary_gps(gps)
    directory = profile_path(name)
    directory.mkdir(parents=True, exist_ok=False)
    data = {"primary_gps": gps, "stock": asdict(Stock()), "plate_thickness_mm": {},
            "beam_wall_mm": {}, "bore_diameters_mm": {}, "materials": {}, "parts": {}}
    (directory / "profile.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return directory


def compatibility():
    return yaml.load((REPO_ROOT / "bom/compatibility.yaml").read_text(encoding="utf-8"),
                     Loader=ProfileLoader)


def select_gps(bom: Bom, gps: str):
    validate_primary_gps(gps)
    options = compatibility()["primary_gps"]
    option = options[gps]
    excluded = {entry["mount"] for entry in options.values()} - {option["mount"]}
    for group in bom.categories:
        group.items = [item for item in group.items if item.id not in excluded]
    receiver = bom.by_id()["3250"]
    receiver.design_ref = str(Path(receiver.design_ref).with_name(option["model"]))
    receiver.unit_cost_usd = option.get("unit_cost_usd", receiver.unit_cost_usd)
    receiver.suppliers = [s for s in receiver.suppliers if s.part_number == option["part_number"]]
    if (len(receiver.suppliers) != 1 or not (REPO_ROOT / receiver.design_ref).is_file()
            or option["mount"] not in bom.by_id()):
        raise ValueError(f"incomplete receiver definition for {gps}")
    receiver.notes = option["notes"]


def check_pairings(variant):
    """Report source drift without asserting physical compatibility."""
    catalog = compatibility()
    items = variant.bom.by_id()
    controller = catalog["controller"]
    firmware = json.loads((REPO_ROOT / "verification/baselines/firmware.json").read_text())
    if (controller["id"] != firmware["controller_bom_id"]
            or controller["target"] != firmware["target"]
            or controller["carrier"] not in catalog["board_models"]
            or firmware["controller"] not in items[controller["id"]].name):
        raise ValueError("controller and firmware records disagree")
    checks = {}
    for key, pair in catalog["board_models"].items():
        layout = REPO_ROOT / items[key].design_ref / pair["layout"]
        layout_hash = sha256(layout.read_bytes()).hexdigest()
        parent = catalog["board_models"][pair.get("embedded_in", key)]
        base = BOARD_MODELS / parent["model"]
        model_hash = sha256(variant.design.steps.get(base, base).read_bytes()).hexdigest()
        if layout_hash != pair["layout_sha256"] and model_hash == parent["model_sha256"]:
            state = "layout changed, reference STEP still selected"
        elif model_hash != parent["model_sha256"]:
            state = "changed STEP requires comparison with layout"
        elif "embedded_in" in pair:
            state = "embedded in " + pair["embedded_in"]
        elif key == "3331":
            state = "reference STEP differs from active board, run --board-fit"
        else:
            state = "matches recorded files"
        checks[key] = {"status": state, "layout_sha256": layout_hash, "model_sha256": model_hash}
    return {"board_models": checks, "controller": controller,
            "mount": catalog["primary_gps"][variant.gps]["mount"]}


def apply_stock(items, stock):
    if stock.tube_wall_mm != Stock.tube_wall_mm:
        dimensions = f"30x{30 - 2 * stock.tube_wall_mm:g}"
        for key in ("1310", "1320", "1412"):
            item = items[key]
            item.spec = item.spec.replace("30x28", dimensions)
            item.purchase_note = item.purchase_note.replace("30x28", dimensions)
            item.unit_cost_usd = None
            item.suppliers = []
    if (stock.sleeve_length_mm, stock.sleeve_diameter_mm) != (Stock.sleeve_length_mm, Stock.sleeve_diameter_mm):
        item = items["1350"]
        item.spec = f"{stock.sleeve_diameter_mm:g}x30 mm sleeve, {stock.sleeve_length_mm:g} mm long"
        item.unit_cost_usd = None
        item.suppliers = []
        item.purchase_note = "Recheck pack coverage for four custom sleeves."


def customize(item: Item, overrides, materials):
    allowed = {"notes", "unit_cost_usd", "supplier"}
    if item.sourcing in MATERIALS or item.id in MECHANICAL or item.id == "1350":
        allowed.update({"material", "finish"})
    fields(overrides, allowed, item.id)
    for key in ("material", "finish"):
        default = materials.get(item.sourcing) if key == "material" else None
        if key in overrides or default is not None:
            value = text(overrides.get(key, default), key)
            if value != getattr(item, key):
                item.unit_cost_usd = None
                item.suppliers = []
                setattr(item, key, value)
    if "notes" in overrides:
        item.notes = " ".join(filter(None, [item.notes, text(overrides["notes"], "notes")]))
    if "supplier" in overrides:
        if item.included_in:
            raise ValueError(f"{item.id} is supplied with {item.included_in}")
        supplier = fields(overrides["supplier"], {"name", "part_number", "url"}, "supplier")
        if "name" not in supplier or not ("part_number" in supplier or "url" in supplier):
            raise ValueError("supplier needs a name and a part number or URL")
        item.suppliers = [Supplier(**{k: text(v, k) for k, v in supplier.items()})]
        item.unit_cost_usd = None
    if "unit_cost_usd" in overrides:
        cost = overrides["unit_cost_usd"]
        if item.included_in or type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0:
            raise ValueError(f"{item.id}: invalid unit_cost_usd or included item")
        item.unit_cost_usd = cost


def editable(item):
    if item.design_ref and item.design_ref.endswith(".json"):
        return "sketch"
    if item.id in MECHANICAL:
        return "mechanical STEP"
    if item.id in PARAMETRIC:
        return "stock"
    return {"3d-print": "STEP", "laser-cut": "STEP", "pcb-assembly": "KiCad",
            "harness": "harness document"}.get(item.sourcing, "purchased")


def harness_section(item, source, destination):
    """Extract the matching section, including upstream shared ranges like HAR-0004 -> HAR-0007."""
    guide = source.read_text(encoding="utf-8")
    headings = list(re.finditer(r"^## HAR-(\d+)(?: -> HAR-(\d+))?", guide, re.M))
    number = int(item.id.split("-")[1])
    relative = Path(os.path.relpath(source.parent, destination)).as_posix()
    for i, heading in enumerate(headings):
        if int(heading[1]) <= number <= int(heading[2] or heading[1]):
            end = headings[i + 1].start() if i + 1 < len(headings) else len(guide)
            section = guide[heading.start():end].replace("Assembly-Guides/", f"{relative}/Assembly-Guides/")
            content = (f"# {item.id} • {item.name}\n\n"
                       f"[Shared guide and quality checks]({relative}/{source.name})\n\n" + section)
            (destination / source.name).write_text(content, encoding="utf-8")
            return
    raise ValueError(f"{item.id} has no section in {source}")


def fork_sources(item, destination):
    """Make a private source copy without stale production exports or editor state."""
    source = REPO_ROOT / item.design_ref
    if item.sourcing == "harness":
        harness_section(item, source, destination)
    elif item.sourcing == "pcb-assembly":
        target = destination / source.name
        target.mkdir()
        for path in source.iterdir():
            if path.name in {"recovered", "EasyEDA_Lib", "EASYEDA_MODELS"}:
                shutil.copytree(path, target / path.name)
            elif path.name.endswith("-lib-table") or path.suffix in {
                ".kicad_sch", ".kicad_pcb", ".kicad_pro", ".kicad_dru"
            }:
                shutil.copy2(path, target)
    elif item.id == "4010":
        for path in source.glob("4010_*.step"):
            shutil.copy2(path, destination)
    else:
        shutil.copy2(source, destination)


def fork(directory, ids):
    variant = resolve(directory)
    items = variant.bom.by_id()
    root = directory / "local"
    if ids == ["all"]:
        ids = [key for key, item in items.items()
               if editable(item) not in {"stock", "purchased"} and not (root / key).exists()
               and key not in variant.sketches and key not in variant.design.spacer_depth_mm
               and key not in variant.clearance and key not in variant.pads]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate IDs")
    for key in ids:
        if key not in items or editable(items[key]) in {"purchased", "stock"}:
            raise ValueError(f"{key} has no active editable file. See the parts catalog.")
        if ((root / key).exists() or key in variant.sketches or key in variant.design.spacer_depth_mm
                or key in variant.clearance or key in variant.pads):
            raise ValueError(f"{key} already has local sources")
    root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory) as temp:
        for key in ids:
            target = Path(temp) / key
            target.mkdir()
            fork_sources(items[key], target)
        for key in ids:
            (Path(temp) / key).rename(root / key)


def repo_path(path):
    return str(path.relative_to(REPO_ROOT) if path.is_relative_to(REPO_ROOT) else path)


def local_sources(item, directory, steps):
    """Resolve local files by their canonical names so CAD labels stay stable."""
    source = REPO_ROOT / item.design_ref
    target = directory / source.name
    if item.sourcing == "pcb-assembly":
        projects = list(target.glob("*.kicad_pro"))
        if len(projects) != 1 or not all(projects[0].with_suffix(s).is_file()
                                         for s in (".kicad_sch", ".kicad_pcb")):
            raise ValueError(f"{target}: missing or ambiguous KiCad project")
        # A board CAD model is independent of the KiCad project.
        models = list(BOARD_MODELS.glob(item.id + "_*.step"))
        if list(directory.glob("*.step")):
            if len(models) != 1 or list(directory.glob("*.step")) != [directory / models[0].name]:
                raise ValueError(f"{item.id}: expected a single matching assembly model")
            steps[models[0]] = directory / models[0].name
        item.production_bom = None
    elif item.id == "4010":
        target = directory
        for model in source.glob("4010_*.step"):
            steps[model] = directory / model.name
    elif editable(item) in {"STEP", "mechanical STEP"}:
        steps[source] = target
    if not (target.is_dir() if source.is_dir() else target.is_file()):
        raise ValueError(f"missing local design {target}")
    item.design_ref = repo_path(target)
    if item.id in MECHANICAL:
        item.notes = (item.notes or "") + " Custom model for fit review. Original supplier fit unconfirmed."
        item.suppliers = []
    item.unit_cost_usd = None


@dataclass
class Variant:
    directory: Path
    gps: str
    bom: Bom
    design: Design
    plates: dict[str, float]
    inactive: list[str]
    beams: dict[str, float]
    sketches: dict[str, Path]
    bores: dict[str, dict[str, float | dict]]
    repair_cap: bool
    density: dict[str, float]
    masses: dict[str, float]
    vendor_repairs: list[str]
    clearance: dict
    pads: dict
    cable: dict | None = None


def resolve(directory: Path) -> Variant:
    raw = yaml.load((directory / "profile.yaml").read_text(encoding="utf-8"), Loader=ProfileLoader)
    fields(raw, {"primary_gps", "materials", "stock", "parts", "plate_thickness_mm",
                 "beam_wall_mm", "spacer_depth_mm", "bottom_plate_shift_y_mm", "bore_diameters_mm", "attachment_board_model",
                 "attachment_offsets_mm", "vendor_repairs", "f9p_mount_shift_mm", "seat_adapters",
                 "cable_passage_mm", "surface_pads_mm", "reliefs_mm", "lower_head_envelope_mm", "repair_cap", "register_faces", "arm_edge_mm", "post_height_mm", "density_g_cm3", "unit_mass_g", "converter_tail_mm"}, "profile")
    gps = raw.get("primary_gps", DEFAULT_PRIMARY_GPS)
    bom = load_bom()
    bom.meta["config"] = directory.name
    select_gps(bom, gps)
    items = bom.by_id()
    stock = Stock(**fields(raw.get("stock", {}), vars(Stock()), "stock"))
    apply_stock(items, stock)
    plates = fields(raw.get("plate_thickness_mm", {}), SKETCH_PLATES, "plate_thickness_mm")
    beams = fields(raw.get("beam_wall_mm", {}), FRAME_BEAMS, "beam_wall_mm")
    spacers = fields(raw.get("spacer_depth_mm", {}), SPACERS, "spacer_depth_mm")
    posts = fields(raw.get("post_height_mm", {}), {"2341"}, "post_height_mm")
    edge = raw.get("arm_edge_mm", 0)
    if type(edge) not in (int, float) or not 0 <= edge < stock.tube_wall_mm:
        raise ValueError("arm_edge_mm must be nonnegative and below the tube wall")
    if edge:
        items["1412"].notes = (items["1412"].notes or "") + f" CAD-only outer end chamfer {edge:g} mm."
    sketches = {}
    for path in sorted((directory / "sketches").glob("*.json")):
        key = path.stem
        if key not in SKETCH_PLATES and key not in FRAME_BEAMS and key not in SPACERS and key != "2341":
            raise ValueError(f"{path}: unknown frame part")
        sketches[key] = path
        items[key].design_ref = repo_path(path)
        if key == "2341":
            posts.setdefault(key, 6)
        elif key in SPACERS:
            spacers.setdefault(key, SPACERS[key])
        elif key in SKETCH_PLATES:
            plates.setdefault(key, SKETCH_PLATES[key])
        else:
            beams.setdefault(key, FRAME_BEAMS[key])
    cable = raw.get("cable_passage_mm")
    if "cable_passage_mm" in raw:
        from quiver.frame import cable_dimensions
        if "2131" not in sketches:
            raise ValueError("2131: channel needs an independent sketch")
        cable_dimensions(cable, spacers["2131"])
        items["2131"].notes = "Native channel trial. Check edges and cable clearance."
        items["2131"].unit_cost_usd = None
    for key, height in posts.items():
        if (key not in sketches or type(height) not in (float, int) or not math.isfinite(height) or height <= 2):
            raise ValueError("2341: post_height_mm requires a sketch and height above 2 mm")
        items[key].spec = f"{height:g} mm posts on reference deck"
        items[key].unit_cost_usd = None
    for key, thickness in {**plates, **beams, **spacers}.items():
        if type(thickness) not in (int, float) or not math.isfinite(thickness) or thickness <= 0:
            raise ValueError(f"{key}: thickness must be a positive finite number")
        if key in spacers:
            if key == "2131" and thickness <= 9.3:
                raise ValueError("2131: depth intersects the wiring notch")
            if (directory / "local" / key).exists():
                raise ValueError(f"{key}: choose spacer depth or local STEP")
            items[key].spec = f"{thickness:g} mm spacer"
        elif key in plates:
            items[key].spec = f"{thickness:g} mm sheet"
            if key == "3324":
                items[key].name = f"BC PCB Heatsink, {thickness:g} mm"
                items[key].notes = "Separate review part. The populated battery board model stays unchanged."
        else:
            section = "100x30" if key == "1221" else "40x40"
            items[key].spec = f"{section}x{thickness:g} mm rectangular tube"
        items[key].unit_cost_usd = None
    bores = fields(raw.get("bore_diameters_mm", {}), BORE_PARTS & items.keys(), "bore_diameters_mm")
    for key, changes in bores.items():
        if key in posts:
            raise ValueError("2341: edit bores in the post sketch")
        if key in spacers:
            raise ValueError(f"{key}: choose spacer geometry or bore groups")
        if not isinstance(changes, dict) or not changes:
            raise ValueError(f"{key}: expected one or more bore groups")
        from quiver.bores import settings as bore_settings
        for group, value in changes.items():
            text(group, "bore group")
            bore_settings(value)
        items[key].unit_cost_usd = None
        changes_text = ", ".join(f"{group} to {d} mm" for group, d in changes.items())
        items[key].notes = " ".join(filter(None, [items[key].notes, "Bore review " + changes_text]))
    materials = fields(raw.get("materials", {}), MATERIALS, "materials")
    for kind, value in materials.items():
        text(value, kind)
    overrides = fields(raw.get("parts", {}), items, "parts")
    steps = {}
    inactive = []
    local = directory / "local"
    if local.exists():
        for path in sorted(local.iterdir()):
            if path.name.startswith("."):
                continue
            item = items.get(path.name)
            if path.name in {"2331", "2333"} and not item and path.is_dir():
                inactive.append(path.name)
                continue
            if not item or editable(item) in {"purchased", "stock"} or not path.is_dir():
                raise ValueError(f"{path}: unknown, inactive or purchased design")
            if path.name in sketches:
                raise ValueError(f"{path.name}: choose a local STEP or a sketch, not both")
            local_sources(item, path, steps)
    clearance = dict(fields(raw.get("reliefs_mm", {}), RELIEF_PARTS & items.keys(), "reliefs_mm"))
    if clearance or "lower_head_envelope_mm" in raw:
        from quiver.fit.clearance import dimensions
        for key, cuts in clearance.items():
            if not isinstance(cuts, dict) or not cuts:
                raise ValueError(f"{key}: named reliefs required")
            for label, values in cuts.items():
                text(label, "relief label")
                dimensions(values, (6, 7))
            items[key].notes = " ".join(filter(None, [items[key].notes,
                "Clearance study only. Check wall thickness and sealing."]))
        if "lower_head_envelope_mm" in raw:
            head = raw["lower_head_envelope_mm"]
            dimensions(head, (2,))
            if not (3 < head[0] <= 10 and 0 < head[1] <= 6):
                raise ValueError("invalid head envelope for M3 comparison")
            clearance["2311"] = head
            items["2311"].notes += " Lower screw heads are trial envelopes. FAST-014 remains unresolved."
        if any(key in bores or (local / key).exists() for key in clearance):
            raise ValueError("clearance trials require unmodified source parts")
    pads = fields(raw.get("surface_pads_mm", {}), RELIEF_PARTS & items.keys(), "surface_pads_mm")
    if pads:
        from quiver.fit.surface_pads import validate
        for key, features in pads.items():
            if (not isinstance(features, dict) or not features or key in bores or (local/key).exists()
                    or features.keys() & clearance.get(key, {}).keys()):
                raise ValueError(f"{key}: expected distinct named pads on a reviewed part")
            for label, spec in features.items():
                text(label, "pad label")
                validate(spec)
            items[key].notes = (items[key].notes or "") + " Added surface pads for CAD review."
    choice = raw.get("attachment_board_model", "reference")
    if choice not in ("reference", "v1.4"):
        raise ValueError("attachment_board_model must be reference or v1.4")
    if choice == "v1.4":
        entry = compatibility()["board_models"]["3331"]
        base = BOARD_MODELS / entry["model"]
        if base in steps:
            raise ValueError("3331: choose a local model or v1.4, not both")
        steps[base] = REPO_ROOT / entry["v14_model"]
        items["3331"].notes += " V1.4 STEP selected for fit review only."
    for path in steps.values():
        if not path.is_file():
            raise ValueError(f"missing STEP {path}")
    for item in items.values():
        customize(item, overrides.get(item.id, {}), materials)
    if items["1310"].material != items["1320"].material:
        raise ValueError("1310 and 1320 share stock and must have the same material")
    offsets = {}
    for site, values in fields(raw.get("attachment_offsets_mm", {}), {"right", "left", "bottom"},
                               "attachment_offsets_mm").items():
        if (not isinstance(values, list) or len(values) != 2 or
                any(type(v) not in (int, float) or not math.isfinite(v) for v in values)):
            raise ValueError(f"{site}: expected two finite in-plane offsets in mm")
        offsets[site] = tuple(values)
    repair = raw.get("repair_cap", False)
    if type(repair) is not bool or (repair and (local / "2412").exists()):
        raise ValueError("repair_cap requires a boolean and the original 2412 source")
    if "2412" in (clearance.keys() | pads.keys()) and not repair:
        raise ValueError("2412 reliefs require repair_cap on the reviewed original")
    if "2412" in bores and not repair:
        raise ValueError("2412 bore edits require repair_cap on the reviewed original")
    if repair:
        items["2412"].unit_cost_usd = None
        items["2412"].notes = (items["2412"].notes or "") + " Repaired cap for digital review."
    density = fields(raw.get("density_g_cm3", {}), {i.material for i in items.values() if i.material},
                     "density_g_cm3")
    masses = fields(raw.get("unit_mass_g", {}), {k for k in items if k.isdigit()}, "unit_mass_g")
    for key, value in [*density.items(), *masses.items()]:
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"{key}: expected a positive finite density or unit mass")
    vendor = raw.get("vendor_repairs", [])
    if (not isinstance(vendor, list) or any(k not in ("3210", "3220", "3410") for k in vendor)
            or len(set(vendor)) != len(vendor)):
        raise ValueError("vendor_repairs requires unique quoted IDs from 3210, 3220, 3410")
    shift = raw.get("f9p_mount_shift_mm", 0.0)
    if type(shift) not in (int, float) or not math.isfinite(shift) or (shift and gps != "holybro-f9p"):
        raise ValueError("f9p_mount_shift_mm requires a finite offset and active F9P mount")
    seat = raw.get("seat_adapters", False)
    if type(seat) is not bool or (seat and ("1113" in plates or any(
            (local / key).exists() for key in ["1113", "1330", "1340"]))):
        raise ValueError("seat_adapters requires a boolean and reference plate, adapters and joints")
    register = raw.get("register_faces", False)
    if type(register) is not bool:
        raise ValueError("register_faces must be boolean")
    if register:
        from quiver.fit.seating import SEATS, SUPPORTS
        locked = SEATS.keys() | SUPPORTS.keys()
        if (not repair or locked & (bores.keys() | clearance.keys() | pads.keys())
                or any((local / key).exists() for key in locked)):
            raise ValueError("register_faces requires original interfaces with the 2412 repair")
    bottom_y = raw.get("bottom_plate_shift_y_mm", 0)
    if type(bottom_y) not in (int, float) or not math.isfinite(bottom_y):
        raise ValueError("bottom_plate_shift_y_mm must be finite")
    tail = raw.get("converter_tail_mm")
    if "converter_tail_mm" in raw:
        from quiver.fit.lead import check_length
        check_length(tail)
        if (local / "3310").exists():
            raise ValueError("converter_tail_mm requires the reviewed main board")
        items["3310"].notes = (items["3310"].notes or "") + " Seven lead ends shortened for CAD review."
    design = Design(stock=stock, steps=steps, arm_edge_mm=edge, post_height_mm=posts,
                    converter_tail_mm=tail, attachment_offsets_mm=offsets, f9p_mount_shift_mm=shift,
                    seat_adapters=seat, register_faces=register, spacer_depth_mm=spacers, bottom_plate_shift_y_mm=bottom_y)
    return Variant(directory, gps, bom, design, plates, inactive,
                   beams, sketches, bores, repair, density, masses, vendor, clearance, pads, cable)


def create_sketches(directory, ids):
    from quiver.frame import extract, save_sketch
    variant = resolve(directory)
    items = variant.bom.by_id()
    choices = SKETCH_PLATES | FRAME_BEAMS | SPACERS | {"2341": 6}
    keys = list(choices) if ids == ["all"] else ids
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate sketch IDs")
    folder = directory / "sketches"
    for key in keys:
        if key not in choices or (directory / "local" / key).exists() or key in variant.sketches or key in variant.bores:
            raise ValueError(f"{key}: expected a sketchable part without an existing copy or bore overrides")
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        for key in keys:
            source = REPO_ROOT / items[key].design_ref
            if key == "2341":
                from quiver.beacon_plate import reference
                _, data = reference(source)
            else:
                data = extract(key, source)
            save_sketch(Path(tmp) / f"{key}.json", data)
        folder.mkdir(exist_ok=True)
        for key in keys:
            (Path(tmp) / f"{key}.json").rename(folder / f"{key}.json")


def build_models(variant, output, *, drawings=False):
    """The review files and assembly must use the same local STEP files."""
    steps = dict(variant.design.steps)
    resized = {}
    spacers = variant.design.spacer_depth_mm
    posts = variant.design.post_height_mm
    if variant.plates or variant.beams or spacers or posts:
        from quiver.frame import bottom_spacer, export_model, extract, face_drawings
        from quiver.review.part import resize_plate
        originals = load_bom().by_id()
        (output / "models").mkdir()
        for key, thickness in (variant.plates | variant.beams | spacers | posts).items():
            original = REPO_ROOT / originals[key].design_ref
            source = steps.get(original, original)
            target = output / "models" / source.name
            data = None
            if key in variant.sketches:
                data = json.loads(variant.sketches[key].read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    raise ValueError(f"{key}: expected a sketch object")
            if key in posts:
                from quiver.beacon_plate import rebuild
                target = target.with_suffix(".brep")
                rebuild(source, data, thickness, target)
            elif key == "2131":
                if variant.cable:
                    from quiver.frame import cable_spacer
                    cable_spacer(data, thickness, variant.cable, target)
                else:
                    bottom_spacer(source, thickness, target, data)
            elif data is not None or key in variant.beams or key in {"2111", "3324"}:
                if data is None:
                    data = extract(key, source)
                export_model(key, data, thickness, target)
                if drawings and key in variant.beams:
                    face_drawings(output / "beam-faces", key, data)
            else:
                resize_plate(source, thickness, target, anchor_bottom=key == "1111")
            steps[original] = target
            resized[key] = (target, thickness)
    if variant.bores:
        from quiver.bores import export_bores
        originals = load_bom().by_id()
        (output / "models").mkdir(exist_ok=True)
        for key, changes in variant.bores.items():
            original = REPO_ROOT / originals[key].design_ref
            target = output / "models" / original.with_suffix(".brep").name
            steps[original] = export_bores(key, steps.get(original, original), changes, target)
            resized[key] = (target, None)
    if variant.clearance or variant.pads:
        from quiver.fit.clearance import export_trial
        from quiver.fit.board import write_csv
        (output / "models").mkdir(exist_ok=True)
        cuts = []
        added = []
        for key in dict.fromkeys([*variant.clearance, *variant.pads]):
            settings = variant.clearance.get(key, {})
            source = REPO_ROOT / variant.bom.by_id()[key].design_ref
            target = output / "models" / source.with_suffix(".brep").name
            for feature in export_trial(key, source, settings, target, variant.pads.get(key)):
                (added if "added_mm3" in feature else cuts).append(feature)
            steps[source] = target
            if key != "2311":  # no change to the printable adapter
                resized[key] = (target, None)
        if cuts:
            write_csv(output / "reliefs.csv", cuts)
        if added:
            write_csv(output / "surface-pads.csv", added)
    if variant.repair_cap and "2412" not in (variant.bores.keys() | variant.clearance.keys() | variant.pads.keys()):
        from build123d import import_step
        from quiver.review.part import cap_candidate
        original = REPO_ROOT / variant.bom.by_id()["2412"].design_ref
        target = output / "models/2412_review_candidate.step"
        target.parent.mkdir(exist_ok=True)
        cap_candidate(import_step(original), sha256(original.read_bytes()).hexdigest(), target)
        steps[original] = target
        resized["2412"] = (target, None)
    if variant.vendor_repairs:
        from quiver.repair import generate
        generate(variant.vendor_repairs, output / "models", steps)
    return replace(variant.design, steps=steps), resized


def write_changes(variant, output):
    """Include automatic receiver selection and cleared historical quotes."""
    base = load_bom().by_id()
    active = variant.bom.by_id()
    with (output / "changes.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["id", "field", "master", "profile"])
        for key, item in base.items():
            if key not in active:
                writer.writerow([key, "selected", "yes", "no"])
                continue
            original, resolved = asdict(item), asdict(active[key])
            for field, value in resolved.items():
                if original[field] != value:
                    writer.writerow([key, field, original[field], value])


def write_review(output, name, status):
    """Summarize only the evidence produced in this build's fresh directory."""
    def rows(path):
        with (output / path).open(newline="", encoding="utf-8") as stream:
            return list(csv.DictReader(stream))

    lines = [f"# Design review for {name}", "",
             "**Open findings**" if status else "Requested steps completed.",
             "This is a digital review. It does not qualify hardware for manufacture or use.",
             "", "## Inputs and outputs", "",
             "- [Selected BOM](bom.csv) and [changes](changes.csv)",
             "- [Settings](profile.yaml) and [resolved sources](design.json)"]
    if (output / "geometry/parts.csv").exists():
        count = len(rows("geometry/parts.csv"))
        lines.append(f"- [Geometry checks](geometry/parts.csv) covered {count} parts.")
        if (output / "geometry/inspection.csv").is_file():
            lines.append("- [Blank inspection worksheet](geometry/inspection.csv) requires separately reviewed tolerances.")
    else:
        lines.append("- Geometry export skipped.")
    lines.append("- [Assembly export](assembly.step)" if (output / "assembly.step").exists()
                 else "- Assembly export skipped.")
    audit = output / "boards/summary.txt"
    lines += ["", "## Electrical checks", ""]
    if audit.exists():
        lines += ["```text", audit.read_text(encoding="utf-8").rstrip(), "```",
                  "", "[Source findings](boards/findings.csv) · [Projected courtyards](boards/courtyards.json) "
                  "· [Schematic components](boards/components.csv) · [Harness flags](boards/harness.csv) "
                  "· [Pin comparison](boards/harness-pins.csv) · [Device roles](boards/endpoints.csv) "
                  "· [Resistor fields](boards/resistor-values.csv) · [Drill review](boards/battery-drills.csv) "
                  "· [Sourcing](boards/sourcing.csv) · [Circuit screens](boards/circuits.csv) "
                  "· [Wire quantities](boards/harness-stock.csv) · [Terminal ranges](boards/harness-terminals.csv) "
                  "· [Possible ties](boards/harness-ties.csv)"]
    else:
        lines.append("KiCad rules and connectivity checks skipped.")
    lines += ["", "## PCB geometry", ""]
    if (output / "board-fit").is_dir():
        bodies = rows("board-fit/substrates.csv")
        mounts = rows("board-fit/mounts.csv")
        lines += ["| Board | Substrate | Layout openings | Model openings |",
                  "| --- | --- | ---: | ---: |"]
        for row in bodies:
            lines.append("| {id} | {status} | {layout_openings} | {model_openings} |".format(**row))
        lines += ["", "[Substrate measurements](board-fit/substrates.csv)", "",
                  "| 3331 site | Maximum hole offset (mm) | Plate alignment | Overlaps with supports |",
                  "| --- | ---: | --- | ---: |"]
        for row in mounts:
            if row["max_hole_offset_mm"]:
                site = row["site"]
                hits = sum(r["site"] == site and r["status"] == "overlap" for r in mounts)
                alignment = "review" if row["misaligned"] == "True" else "matched"
                lines.append(f"| {site} | {row['max_hole_offset_mm']} | {alignment} | {hits} |")
        if (output / "board-fit/spacers.csv").is_file():
            stack = rows("board-fit/spacers.csv")
            issues = [r["site"] for r in stack if r["misaligned"] == "True"]
            lines += ["", "[Spacer bolt rims](board-fit/spacers.csv) compare both mating faces. "
                      + ("Review " + ", ".join(issues) + "." if issues else "All three patterns align.")]
        lines += ["", "[Mount checks](board-fit/mounts.csv) cover the three populated 3331 models "
                  "against the plates and spacers only. Face contact can have zero overlap. "
                  "Clearance, tolerances and connector engagement remain unverified."]
    else:
        lines.append("PCB geometry checks skipped. The reference 3331 model has known fit issues.")
    lines += ["", "## Assembly review", ""]
    if (output / "printing.json").is_file():
        lines.append("[Print mass scenario](printing.json) excludes embedded hardware.")
    if (output / "hinges.csv").is_file():
        lines.append("[Hinge axes](hinges.csv) and [four socket comparisons](arms.csv) use the selected geometry.")
    if (output / "seating.csv").is_file():
        lines.append("[Registered contact planes](seating.csv) are nominal CAD datums only.")
    if (output / "models/repairs.csv").is_file():
        lines += ["[Vendor model repairs](models/repairs.csv) apply to this review only.", ""]
    if (output / "mount-fit").is_dir():
        lines += ["[Mount and board comparison](mount-fit/pairs.csv) covers 2311 against 3310.", ""]
        if (output / "mount-fit/leads.csv").is_file():
            lines += ["[Seven modeled lead ends](mount-fit/leads.csv) use an assumed protrusion. "
                      "The [local STEP](mount-fit/mount-and-ends.step) contains the mount and those ends only. "
                      "Solder geometry, tolerances and vibration are excluded.", ""]
    if (output / "battery-fit").is_dir():
        lines += ["[Battery overlaps](battery-fit/summary.csv) cover 2312, 2313 and 3320. "
                  "See the [intersection solids](battery-fit/contacts.csv) for assembly coordinates. "
                  "STEP files contain only the overlapping regions, in millimetres.", ""]
    if (output / "interference").is_dir():
        counts = json.loads((output / "interference/summary.json").read_text())
        lines += ["[Static interference](interference/review.html) covered {instances} placed "
                  "instances. The [pair list](interference/pairs.csv) includes candidates from "
                  "{instance_pairs} comparisons.".format(**counts), "",
                  "| Pairs with overlap | Pairs with incomplete checks |",
                  "| ---: | ---: |", "| {overlaps} | {incomplete} |".format(**counts), "",
                  "A pair can appear in both counts. Incomplete checks may miss overlaps."]
    else:
        lines.append("Assembly interference check skipped.")
    if (output / "surface-pads.csv").is_file():
        lines.append("[Added surface pads](surface-pads.csv) need independent fit and stress review.")
    if (output / "reliefs.csv").is_file():
        lines.append("[Relief cuts](reliefs.csv) are trial geometry. Verify remaining walls and seal interfaces.")
    if (output / "mass/distribution.json").is_file():
        lines.append("[Partial tensor scenarios](mass/distribution.json) vary print fill and propeller mass share.")
    if (output / "mass/budget.json").is_file():
        lines.append("[Alternate grouped subtotal](mass/budget.json) excludes unassigned components.")
    if (output / "assembly.html").is_file():
        lines += ["", "[Offline 3D assembly and mass editor](assembly.html)", ""]
    if (output / "mass").is_dir():
        info = json.loads((output / "mass/summary.json").read_text())
        lines += ["", "[Partial mass estimate](mass/instances.csv) covers {included} of {instances} "
                  "CAD instances. The subtotal is {subtotal_g} g. The [centroid and inertia](mass/summary.json) "
                  "apply only to this subset.".format(**info)]
    else:
        lines += ["", "Mass estimate skipped."]
    (output / "review.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(variant, *, parts=False, boards=False, board_fit=False, assembly=False,
        mass=False, interference=False, battery_fit=False, mount_fit=False, viewer=False, jobs=1,
        print_budget=False, joints=False, distribution=False, cli="kicad-cli"):
    """Build reports together in a fresh directory, preserving older runs."""
    if distribution:
        if not (variant.directory / "mass-groups.yaml").is_file():
            raise ValueError("distribution requires a documented mass-groups.yaml")
        mass = print_budget = True
    parts = parts or print_budget
    name = variant.directory.name
    parent = OUTPUT / name
    parent.mkdir(parents=True, exist_ok=True)
    status = 0
    with tempfile.TemporaryDirectory(dir=parent) as temp:
        output = Path(temp) / "review"
        output.mkdir()
        (output / "bom.csv").write_text(render_csv(variant.bom, design_fields=True), encoding="utf-8")
        write_changes(variant, output)
        design, resized = build_models(variant, output, drawings=parts)
        pairings = check_pairings(variant)
        for key, check in pairings["board_models"].items():
            if "changed" in check["status"] or "differs" in check["status"]:
                print(f"Review {key}: {check['status']}")
        manifest = {
            "pairings": pairings,
            "profile": name, "primary_gps": variant.gps, "stock": asdict(variant.design.stock),
            "plate_thickness_mm": variant.plates,
            "beam_wall_mm": variant.beams,
            "spacer_depth_mm": design.spacer_depth_mm,
            "bottom_plate_shift_y_mm": design.bottom_plate_shift_y_mm,
            "bore_diameters_mm": variant.bores,
            **({"cable_passage_mm": variant.cable} if variant.cable else {}),
            **({"surface_pads_mm": variant.pads} if variant.pads else {}),
            **({"clearance": variant.clearance} if variant.clearance else {}),
            "attachment_offsets_mm": design.attachment_offsets_mm,
            "converter_tail_mm": design.converter_tail_mm,
            "arm_edge_mm": design.arm_edge_mm, "post_height_mm": design.post_height_mm,
            "repair_cap": variant.repair_cap,
            "vendor_repairs": variant.vendor_repairs,
            "f9p_mount_shift_mm": design.f9p_mount_shift_mm,
            "seat_adapters": design.seat_adapters,
            "register_faces": design.register_faces,
            "density_g_cm3": variant.density,
            "unit_mass_g": variant.masses,
            "sketches": {key: sha256(path.read_bytes()).hexdigest()
                         for key, path in variant.sketches.items()},
            "inactive_local_designs": variant.inactive,
            "models": {
                str(src.relative_to(REPO_ROOT)): {
                    "path": str(dst.relative_to(output)) if dst.is_relative_to(output) else repo_path(dst),
                    "base": "review" if dst.is_relative_to(output) else "repository",
                    "sha256": sha256(dst.read_bytes()).hexdigest(),
                } for src, dst in design.steps.items()
            },
            "local_files": {
                str(p.relative_to(variant.directory)): sha256(p.read_bytes()).hexdigest()
                for p in sorted((variant.directory / "local").rglob("*"))
                if p.is_file() and p.suffix not in {".kicad_prl", ".lck", ".zip"}
            },
            "parts": {i.id: dict(asdict(i), editable=editable(i)) for i in variant.bom.items()},
        }
        (output / "design.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        if variant.sketches:
            (output / "sketches").mkdir()
            for path in variant.sketches.values():
                shutil.copy2(path, output / "sketches")
        if parts:
            from quiver.review.part import generate
            (output / "geometry").mkdir()
            generate(output / "geometry", variant.bom, resized=resized)
        if print_budget:
            from quiver.print_budget import study
            study(output / "geometry", output / "printing.json")
        if boards:
            from quiver.review.board import audit
            status = audit(cli, output / "boards", variant.bom)
        if board_fit:
            from quiver.fit.board import review
            fit_status = review(cli, output / "board-fit", variant.bom, design,
                                compatibility()["board_models"], BOARD_MODELS)
            status = max(status, fit_status)
        if mount_fit:
            from quiver.fit.lead import review as review_mount
            with use_design(design):
                status = max(status, review_mount(output / "mount-fit"))
        if battery_fit:
            from quiver.fit.battery import review_battery
            with use_design(design):
                status = max(status, review_battery(output / "battery-fit"))
        if assembly or mass or interference or viewer or joints:
            from quiver.assembly import export_model, make_assembly
            from quiver.fit.interference import instances, render, scan
            with use_design(design):
                model = make_assembly(primary_gps=variant.gps)
            placed = instances(model, variant.bom)
            if design.register_faces:
                from quiver.fit.board import write_csv
                from quiver.fit.seating import verify
                write_csv(output / "seating.csv", verify(placed))
            if joints:
                from quiver.fit.board import write_csv
                from quiver.fit.seating import arm_sections, hinge_axes
                write_csv(output / "hinges.csv", hinge_axes(placed))
                sockets = arm_sections(placed, edge=design.arm_edge_mm)
                write_csv(output / "arms.csv", sockets)
                if any(row["overlap_mm3"] > 0 for row in sockets):
                    status = max(status, 1)
            if assembly:
                export_model(model, output / "assembly.step")
            if mass or viewer:
                from quiver.mass import estimate
                estimate(placed, variant, output / "mass")
                groups = variant.directory / "mass-groups.yaml"
                if groups.is_file():
                    from quiver.mass import budget_file
                    budget_file(output / "mass", groups)
            if distribution:
                from quiver.distribution import study as distribution_study
                distribution_study(placed, output)
            if interference:
                status = max(status, scan(placed, output / "interference", jobs=jobs))
                render(output / "interference", name)
            if viewer:
                from quiver.assembly_view import mesh, render as render_view
                render_view(output, {k: mesh(v) for k, v in placed.items()}, variant.directory / "profile.yaml")
        write_review(output, name, status)
        # Keep each run with its own inputs and reports. Never mix exports from
        # a previous configuration with results of a partial run.
        shutil.copy2(variant.directory / "profile.yaml", output / "profile.yaml")
        target = parent / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        output.rename(target)
    return status, target


def editor(variant, *, destination=None):
    """Render a self-contained, offline editor. It never writes to the input profile."""
    if not variant.sketches:
        raise ValueError("use the sketch command first or open the frame profile")
    settings = yaml.load((variant.directory / "profile.yaml").read_text(encoding="utf-8"),
                         Loader=ProfileLoader)
    thickness = variant.plates | variant.beams | variant.design.spacer_depth_mm | variant.design.post_height_mm
    items = variant.bom.by_id()
    parts = {
        key: {"title": items[key].name, "thickness": thickness[key],
              "sketch": json.loads(path.read_text(encoding="utf-8"))}
        for key, path in variant.sketches.items()
    }
    data = json.dumps({"parts": parts, "profile": settings, "name": variant.directory.name},
                      allow_nan=False).replace("<", r"\u003c")
    template = (REPO_ROOT / "profiles/templates/editor.html.in").read_text(encoding="utf-8")
    target = destination or OUTPUT / variant.directory.name / "editor.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(template.replace("__PROFILE_DATA__", data), encoding="utf-8")
    return target


def list_bores(variant, ids):
    from build123d import import_step
    from quiver.bores import groups
    from quiver.review.part import printable_body
    items = variant.bom.by_id()
    for key in ids:
        if key not in BORE_PARTS or key not in items:
            raise ValueError(f"{key}: unsupported or inactive part for bore review")
        if key in variant.sketches:
            raise ValueError(f"{key}: edit the holes in sketches/{key}.json or use the offline editor")
        source = REPO_ROOT / items[key].design_ref
        with tempfile.TemporaryDirectory() as work:
            body = printable_body(key, import_step(source), sha256(source.read_bytes()).hexdigest(), Path(work))
        for group, bores in sorted(groups(body).items()):
            print(f"{key}  {group:20}  {len(bores)} bores")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("create", "list", "fork", "sketch", "bores", "editor", "build"):
        sub = commands.add_parser(command)
        sub.add_argument("name", help="profile folder under profiles/")
        if command == "create":
            sub.add_argument("--gps", choices=PRIMARY_GPS_OPTIONS, default=DEFAULT_PRIMARY_GPS)
        if command == "bores":
            sub.add_argument("ids", nargs="+", help="mount or enclosure IDs to inspect")
        if command in {"fork", "sketch"}:
            sub.add_argument("ids", nargs="+", help="one or more part IDs, or all")
        if command == "build":
            sub.add_argument("--parts", action="store_true", help="check and export DXFs and meshes")
            sub.add_argument("--boards", action="store_true", help="review four KiCad projects")
            sub.add_argument("--board-fit", action="store_true",
                             help="compare PCB bodies and check attachment board overlaps")
            sub.add_argument("--assembly", action="store_true", help="export the configured assembly STEP")
            sub.add_argument("--jobs", type=int, default=1, help="parallel processes for --interference")
            sub.add_argument("--distribution", action="store_true", help="study partial mass tensor sensitivity")
            sub.add_argument("--print-budget", action="store_true", help="include part exports and print mass study")
            sub.add_argument("--joints", action="store_true", help="measure reference hinge bores and socket overlaps")
            sub.add_argument("--viewer", action="store_true", help="offline 3D assembly and editable mass profile")
            sub.add_argument("--mass", action="store_true", help="estimate mass of covered CAD instances")
            sub.add_argument("--mount-fit", action="store_true", help="check 2311 against the placed main PCB")
            sub.add_argument("--battery-fit", action="store_true", help="locate 3410 contacts with 2312, 2313 and 3320")
            sub.add_argument("--interference", action="store_true", help="check static assembly overlaps")
            sub.add_argument("--cli", default="kicad-cli", help="KiCad CLI path for board checks")
    args = parser.parse_args()
    try:
        directory = profile_path(args.name)
        if args.command == "create":
            print(create(args.name, args.gps) / "profile.yaml")
        elif args.command == "bores":
            list_bores(resolve(directory), args.ids)
        elif args.command == "editor":
            print(editor(resolve(directory)))
        elif args.command == "sketch":
            create_sketches(directory, args.ids)
            print(directory / "sketches")
        elif args.command == "fork":
            fork(directory, args.ids)
            print(directory / "local")
        elif args.command == "list":
            for item in resolve(directory).bom.items():
                print(f"{item.id:10} {editable(item):18} {item.name}")
        else:
            if args.jobs < 1 or (args.jobs > 1 and not args.interference):
                parser.error("--jobs must be positive and requires --interference when above one")
            status, target = run(resolve(directory), jobs=args.jobs, parts=args.parts, boards=args.boards,
                                 board_fit=args.board_fit, assembly=args.assembly, mass=args.mass, viewer=args.viewer,
                                 print_budget=args.print_budget, joints=args.joints, distribution=args.distribution,
                                 interference=args.interference, battery_fit=args.battery_fit,
                                 mount_fit=args.mount_fit, cli=args.cli)
            print(f"Review files: {target}")
            return status
    except (OSError, ValueError, RuntimeError, TypeError, BomError, yaml.YAMLError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
