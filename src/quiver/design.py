"""Per-build CAD inputs. No process-wide mutation of the reference model."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import math
from pathlib import Path


FRAME_PLATES = {"1111": 1, "1112": 1, "1113": 4}
SPACERS = {"2111": 30, "2131": 30}
FRAME_BEAMS = {"1211": 1, "1212": 1, "1221": 2}


@dataclass(frozen=True)
class Stock:
    tube_wall_mm: float = 1
    sleeve_length_mm: float = 66
    sleeve_diameter_mm: float = 40

    def __post_init__(self):
        for key, value in vars(self).items():
            if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{key} must be a positive finite number")
        # Fixed 30 mm outside diameter, 500 mm skids and joint centres at ±123.
        if self.tube_wall_mm >= 15:
            raise ValueError("tube_wall_mm leaves no bore")
        if self.sleeve_diameter_mm <= 30 or self.sleeve_length_mm >= 127:
            raise ValueError("sleeves need a positive wall and must stop before the joint centres")


@dataclass(frozen=True)
class Design:
    stock: Stock = Stock()
    steps: dict[Path, Path] = field(default_factory=dict)
    attachment_offsets_mm: dict[str, tuple[float, float]] = field(default_factory=dict)
    f9p_mount_shift_mm: float = 0.0
    seat_adapters: bool = False
    register_faces: bool = False
    spacer_depth_mm: dict[str, float] = field(default_factory=dict)
    bottom_plate_shift_y_mm: float = 0
    converter_tail_mm: float | None = None
    arm_edge_mm: float = 0
    post_height_mm: dict[str, float] = field(default_factory=dict)


def attachment_shift(site):
    """Move the plate and its PCB together along the outward spacer normal."""
    design = current.get()
    key = "2131" if site == "bottom" else "2111"
    depths = design.spacer_depth_mm if design else {}
    delta = depths.get(key, SPACERS[key]) - SPACERS[key]
    offset = design.bottom_plate_shift_y_mm if design else 0
    return {"right": (delta, 0, 0), "left": (-delta, 0, 0), "bottom": (0, offset, -delta)}[site]


current = ContextVar[Design | None]("quiver_design", default=None)


@contextmanager
def use_design(design: Design):
    """Apply input substitutions only while constructing this assembly."""
    token = current.set(design)
    try:
        yield
    finally:
        current.reset(token)
