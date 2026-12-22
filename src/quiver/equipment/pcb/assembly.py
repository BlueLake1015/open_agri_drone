"""BOM 3300 - PCB subassembly.

Custom PCBs for the distributed board architecture.

    Main PCB (3310)  — power/data distribution hub, sits on the upper plate
    BC PCB (3320)    — front PCB, dZ offset to match reference
    Attach PCBs (3331) — one per attachment interface (right, left, rear)

        Top view:
                    (+Y)
                    |
                Main PCB (3310)
            ┌────────────────┐
    Left    │                │  Right
    Attach  │    center      │  Attach
    PCB     │                │  PCB
            └────────────────┘
                BC PCB (3320)
                    |
                Rear Attach PCB

Vendor parts in steps/vendor/:
    3310_main_pcb.step      Main PCB, Dev-Kit V1.2 (dZ -7.40, extract_solids >=50mm³)
    3320_bc_pcb.step        BC PCB V1.3 with heatsink and connectors (dZ -23.497, extract_solids >=1mm³)
    3331_attach_pcb.step    Attachment interface PCB (used 3x, rotated per position)

The 3310 assembly includes the 3330 carrier. The original 3331 model
differs from the active KiCad layout. See verification/README.md for
substrate comparisons and the separate V1.4 profile.

Poses are full rigid transforms (see quiver.common.place) from the Fusion
360 v148 master.
"""

from pathlib import Path

from build123d import Compound

from quiver.common import load_step, place
from quiver.design import attachment_shift, current

_DIR = Path(__file__).parent

# Main PCB Z offset: the board rests on the 2311 adapter (Fusion v148).
_MAIN_PCB_DZ = -7.40

# BC PCB Z offset: the board sits in the 2312 mount (Fusion v148).
_BC_PCB_DZ = -23.497

# Attachment PCB poses: STEP origin (mm), intrinsic XYZ rotation (deg)
_RIGHT_ATTACH_POSE = ((182.94, 133.0023, 38.1179), (0, 90, 0))
_LEFT_ATTACH_POSE = ((-182.94, -133.0023, 38.1179), (180, -90, 0))
_REAR_ATTACH_POSE = ((-133.0, 110.0, -158.55), (180, 0, 90))


def attachment_boards():
    """Use the same model and placements for the assembly and interference review."""
    design = current.get()
    offsets = design.attachment_offsets_mm if design else {}
    for site, pose in (("right", _RIGHT_ATTACH_POSE), ("left", _LEFT_ATTACH_POSE),
                       ("bottom", _REAR_ATTACH_POSE)):
        attach = load_step(_DIR, "3331_attach_pcb", vendor=True)
        if attach:
            u, v = offsets.get(site, (0, 0))
            delta = (u, v, 0) if site == "bottom" else (0, u, v)
            pos = tuple(a + b + c for a, b, c in zip(pose[0], delta, attachment_shift(site)))
            yield site, place(attach, pos, pose[1])


def battery_board():
    """Load 3320 with the same simplification and pose for all reviews."""
    bc_pcb = load_step(
        _DIR, "3320_bc_pcb", vendor=True,
        extract_solids=True, min_solid_volume=1.0,
    )
    if bc_pcb:
        place(bc_pcb, (0, 0, _BC_PCB_DZ))
    return bc_pcb


def main_board():
    """Place the filtered 3310 assembly and return any trial offcuts separately."""
    # --- Main PCB — Z offset only ---
    # extract_solids with min_solid_volume drops tiny SMD components
    # that overwhelm the viewer (1607 → ~206 solids).

    main_pcb = load_step(
        _DIR, "3310_main_pcb", vendor=True,
        extract_solids=True, min_solid_volume=50.0,
    )
    if main_pcb:
        place(main_pcb, (0, 0, _MAIN_PCB_DZ))
        design = current.get()
        if design and design.converter_tail_mm is not None:
            from quiver.lead_fit import trial
            source = _DIR / "steps/vendor/3310_main_pcb.step"
            return trial(main_pcb, design.converter_tail_mm, design.steps.get(source, source))
    return main_pcb, []


def make_assembly() -> Compound | None:
    """Build the PCB subassembly from imported STEP files."""
    children = []

    main_pcb, _ = main_board()
    if main_pcb:
        children.append(main_pcb)

    # --- BC PCB — Z offset only ---

    bc_pcb = battery_board()
    if bc_pcb:
        children.append(bc_pcb)

    # --- Attachment PCBs — one per interface ---

    children.extend(board for _, board in attachment_boards())

    if not children:
        return None
    return Compound(children=children, label="PCB")
