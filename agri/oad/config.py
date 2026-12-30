"""Load the design configuration (single source of truth)."""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
PROJECT_ROOT = REPO_ROOT.parent   # the whole aircraft repository, one level up
DEFAULT_DESIGN = REPO_ROOT / "config" / "quiver.yaml"

INCH = 0.0254


def load_design(path: str | Path | None = None, overrides: dict | None = None) -> dict[str, Any]:
    """Read the YAML design file and apply optional nested overrides.

    >>> d = load_design(overrides={"spray": {"speed_mps": 5.0}})
    >>> d["spray"]["speed_mps"]
    5.0
    """
    p = Path(path) if path else DEFAULT_DESIGN
    with open(p, "r", encoding="utf-8") as f:
        design = yaml.safe_load(f)
    if overrides:
        design = deep_update(design, overrides)
    return design


def deep_update(base: dict, upd: dict) -> dict:
    """Return a copy of *base* with *upd* merged in recursively."""
    out = copy.deepcopy(base)
    for k, v in upd.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_update(out[k], v)
        else:
            out[k] = v
    return out
