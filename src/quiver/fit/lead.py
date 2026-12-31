"""Model the seven observed converter lead contacts in the 2311 / 3310 stack."""
import csv
from hashlib import sha256
from math import isclose, pi

from build123d import Compound, Plane, Solid, export_step

from quiver.fit.board import common_solids, write_csv
from quiver.bom import REPO_ROOT
from quiver.common import load_step, place
from quiver.fit.interference import scan

AXES = REPO_ROOT / "verification/baselines/fit-review/mount-drills.csv"
AXES_HASH = "5a2864d7d79f2e3d348b6832bfaf1496fc62a65ee19116a910cc1aaa0a71d9f0"
BOARD_HASH = "ddfa71217d99512a2b92945e2e4d6acefd4a35032be559f809394e19ece0cb7a"
# Nominal unmodified converter ends in the placed STEP, and their cross-sectional areas.
SECTIONS = {"PS2": (23.465, pi / 4), "U4": (24.195, 0.15)}


def check_length(value):
    # The shortest of the seven reference tails protrudes 2.405 mm.
    if type(value) not in (int, float) or not 0 < value < 2.405:
        raise ValueError("converter_tail_mm must be positive and shorter than both original tails")


def shorten(solid, x, y, ref, underside, length):
    """Limit the operation to one straight tail. Verify the removed volume analytically."""
    check_length(length)
    z, area = SECTIONS[ref]
    end = underside - length
    cutter = Solid.make_cylinder(0.75, end - z + 1, Plane((x, y, z - 1)))
    removed = common_solids(solid, cutter)
    expected = area * (end - z)
    if len(removed) != 1 or not isclose(removed[0].volume, expected, abs_tol=1e-6):
        raise ValueError(f"{ref}: unexpected lead section or tip position")
    changed = solid.cut(cutter)
    if (len(changed.solids()) != 1 or not changed.is_valid
            or not isclose(solid.volume - changed.volume, expected, abs_tol=1e-6)):
        raise ValueError(f"{ref}: lead cut changed unrelated geometry")
    return changed.solids()[0], removed[0]


def trial(board, length, source):
    """Use only the reviewed vendor model and the seven measured lead axes."""
    check_length(length)
    if sha256(source.read_bytes()).hexdigest() != BOARD_HASH or sha256(AXES.read_bytes()).hexdigest() != AXES_HASH:
        raise ValueError("changed 3310 source or contact locations require a new lead review")
    solids = list(board.solids())
    if len(solids) != 206:
        raise ValueError("3310 solid inventory changed")
    underside = solids[55].bounding_box().min.Z
    if not isclose(underside, 26.6, abs_tol=1e-5):
        raise ValueError("unexpected 3310 substrate datum")
    removed = []
    with AXES.open(newline="", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            x, y = float(row["box_center_x_mm"]), float(row["box_center_y_mm"])
            index = int(row["board_solid"])
            solids[index], piece = shorten(solids[index], x, y, row["nearest_ref"], underside, length)
            removed.append(piece)
    result = Compound(solids, label=board.label)
    if len(result.solids()) != len(solids):
        raise ValueError("3310 solid count changed during lead review")
    return result, removed


def review(output):
    """Recheck the complete two-instance pair and report distances for the selected ends."""
    from quiver.equipment.pcb.assembly import main_board
    from quiver.supporting_structure.equipment_mount import assembly as mounts

    board, removed = main_board()
    mount = load_step(mounts._DIR, "2311_main_pcb_mount")
    if not board or not mount:
        raise ValueError("missing main board or mount")
    place(mount, (0, 0, mounts._MAIN_PCB_MOUNT_DZ))
    status = scan({"2311_main_pcb_mount-1": mount, "3310_main_pcb-1": board}, output)
    if not removed:
        return status
    solids = board.solids()
    underside = solids[55].bounding_box().min.Z
    rows = []
    ends = []
    with AXES.open(newline="", encoding="utf-8") as stream:
        for row, piece in zip(csv.DictReader(stream), removed, strict=True):
            x, y = float(row["box_center_x_mm"]), float(row["box_center_y_mm"])
            probe = Solid.make_cylinder(0.75, 4, Plane((x, y, underside - 4)))
            tip, = common_solids(solids[int(row["board_solid"])], probe)
            ends.append(tip)
            gap = tip.distance_to(mount)
            if gap < 0 or not isclose(piece.bounding_box().max.Z, tip.bounding_box().min.Z, abs_tol=1e-5):
                raise ValueError("inconsistent tip location")
            rows.append(dict(ref=row["nearest_ref"], pad=row["nearest_pad"],
                             original_mm=round(underside - piece.bounding_box().min.Z, 6),
                             trial_mm=round(underside - tip.bounding_box().min.Z, 6),
                             removed_mm3=round(piece.volume, 7), mount_gap_mm=round(gap, 6)))
    write_csv(output / "leads.csv", rows)
    # A compact review model in placed coordinates. Exclude all unrelated board details.
    if not export_step(Compound([mount, *ends]), output / "mount-and-ends.step"):
        raise ValueError("mount review STEP export failed")
    return status
