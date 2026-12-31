"""Spray deposition accounting: where did the liquid actually land, and how evenly?

The vehicle is a moving line source. Over a time step dt it emits
`flow * dt` litres, spread across-track according to the nozzle pattern and
along-track over the distance travelled. We accumulate that on a ground grid in
litres per hectare, which gives:

* coverage  - fraction of the target area that received >= a usable dose,
* CV        - coefficient of variation of the dose inside the target area
              (the standard uniformity measure in ISO 5682-2 / ASABE S386),
* over/under application, off-target (drift-proxy) loss,
* an as-applied map that can be compared with the plan.

Deliberately NOT modelled: droplet transport, evaporation, canopy capture.
This is a *delivery* model (what the machine put out and where it pointed), not
a drift model. Use it to validate control and guidance, not to predict residues.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np


@dataclass
class DepositionGrid:
    """Accumulates litres on a regular grid; reports L/ha."""
    xmin: float
    ymin: float
    xmax: float
    ymax: float
    cell_m: float = 0.25
    litres: np.ndarray = field(init=False)

    def __post_init__(self):
        self.nx = max(1, int(math.ceil((self.xmax - self.xmin) / self.cell_m)))
        self.ny = max(1, int(math.ceil((self.ymax - self.ymin) / self.cell_m)))
        self.litres = np.zeros((self.ny, self.nx))

    @classmethod
    def for_polygon(cls, poly, cell_m: float = 0.25, margin_m: float = 5.0) -> "DepositionGrid":
        minx, miny, maxx, maxy = poly.bounds
        return cls(minx - margin_m, miny - margin_m, maxx + margin_m, maxy + margin_m, cell_m)

    @property
    def cell_area_ha(self) -> float:
        return self.cell_m ** 2 / 10000.0

    @property
    def rate_lpha(self) -> np.ndarray:
        return self.litres / self.cell_area_ha

    def xy(self) -> tuple[np.ndarray, np.ndarray]:
        x = self.xmin + (np.arange(self.nx) + 0.5) * self.cell_m
        y = self.ymin + (np.arange(self.ny) + 0.5) * self.cell_m
        return np.meshgrid(x, y)

    # -- deposition -------------------------------------------------------
    def deposit(self, x: float, y: float, heading_rad: float, volume_l: float,
                pattern_offsets: np.ndarray, pattern_weights: np.ndarray,
                travel_m: float = 0.0) -> None:
        """Lay `volume_l` litres at position (x,y), spread across-track by the
        pattern and along-track over `travel_m` (the distance covered this step).

        The across-track pattern is given as sample offsets [m] with weights that
        sum to 1 (see `pattern_from_design`). Sub-stepping along the path keeps
        fast flight from leaving gaps in the grid.

        Each sample is spread over a cell-sized box rather than dropped into the
        cell its centre lands in. A cell's value is the *average* rate over that
        cell, which is the integral of the pattern across it, and spreading a
        point mass over one cell width is exactly that integral. Dropping it in
        whole instead makes the answer depend on where the grid lines happen to
        fall: on this design it put 17 % of across-track variation into a
        pattern that really has 9 %, and the error grew as the grid was refined.
        See `test_deposition_is_independent_of_grid_resolution`.
        """
        if volume_l <= 0:
            return
        n_sub = max(1, int(math.ceil(travel_m / (self.cell_m * 0.5))))
        ch, sh = math.cos(heading_rad), math.sin(heading_rad)
        # across-track unit vector is heading rotated by +90 deg
        ax, ay = -sh, ch
        for s in range(n_sub):
            f = (s + 0.5) / n_sub - 0.5
            cx, cy = x + ch * travel_m * f, y + sh * travel_m * f
            px = cx + ax * pattern_offsets
            py = cy + ay * pattern_offsets
            share = volume_l / n_sub * pattern_weights
            # Box of one cell, split between the two cells it straddles on each axis.
            fx = (px - self.xmin) / self.cell_m - 0.5
            fy = (py - self.ymin) / self.cell_m - 0.5
            ix, iy = np.floor(fx).astype(int), np.floor(fy).astype(int)
            tx, ty = fx - ix, fy - iy
            for di, wx in ((0, 1.0 - tx), (1, tx)):
                for dj, wy in ((0, 1.0 - ty), (1, ty)):
                    jx, jy = ix + di, iy + dj
                    ok = (jx >= 0) & (jx < self.nx) & (jy >= 0) & (jy < self.ny)
                    if not ok.any():
                        continue
                    np.add.at(self.litres, (jy[ok], jx[ok]), (share * wx * wy)[ok])

    # -- metrics ----------------------------------------------------------
    def mask_for_polygon(self, poly) -> np.ndarray:
        from shapely.geometry import Point
        from shapely.prepared import prep
        X, Y = self.xy()
        pp = prep(poly)
        m = np.zeros(X.shape, bool)
        for j in range(self.ny):
            for i in range(self.nx):
                m[j, i] = pp.contains(Point(X[j, i], Y[j, i]))
        return m

    def metrics(self, target_mask: np.ndarray, target_rate_lpha: float,
                usable_fraction: float = 0.5) -> dict:
        r = self.rate_lpha
        inside = r[target_mask]
        outside = r[~target_mask]
        covered = inside >= usable_fraction * target_rate_lpha
        return {
            "target_cells": int(target_mask.sum()),
            "target_area_ha": float(target_mask.sum() * self.cell_area_ha),
            "applied_l": float(self.litres.sum()),
            "applied_on_target_l": float(self.litres[target_mask].sum()),
            "off_target_l": float(self.litres[~target_mask].sum()),
            "off_target_fraction": float(self.litres[~target_mask].sum() / max(self.litres.sum(), 1e-12)),
            "mean_rate_lpha": float(inside.mean()) if inside.size else 0.0,
            "mean_rate_error_pct": float((inside.mean() / target_rate_lpha - 1) * 100) if inside.size else -100.0,
            "cv_pct": float(inside.std() / inside.mean() * 100) if inside.size and inside.mean() > 0 else float("nan"),
            "coverage_fraction": float(covered.mean()) if inside.size else 0.0,
            "gap_fraction": float(1 - covered.mean()) if inside.size else 1.0,
            "over_applied_fraction": float((inside > 1.5 * target_rate_lpha).mean()) if inside.size else 0.0,
            "p05_rate_lpha": float(np.percentile(inside, 5)) if inside.size else 0.0,
            "p95_rate_lpha": float(np.percentile(inside, 95)) if inside.size else 0.0,
            "max_outside_rate_lpha": float(outside.max()) if outside.size else 0.0,
        }


def pattern_from_design(design: dict, n_samples: int = 81,
                        cell_m: float | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Discrete across-track pattern (offsets [m], weights summing to 1).

    Give `cell_m` and the samples are spaced a quarter of a grid cell apart, so
    that refining the grid cannot open gaps between them. Without it the caller
    gets whatever `n_samples` asks for, which is only safe on a grid coarser
    than the sample spacing.
    """
    from .spray import lateral_pattern
    x, prof = lateral_pattern(design)
    if cell_m:
        n_samples = max(n_samples, int(math.ceil((x.max() - x.min()) / (cell_m / 4))) + 1)
    xs = np.linspace(x.min(), x.max(), n_samples)
    w = np.interp(xs, x, prof)
    w = np.clip(w, 0, None)
    s = w.sum()
    return xs, (w / s if s > 0 else w)


def uniform_pattern(swath_m: float, n_samples: int = 41) -> tuple[np.ndarray, np.ndarray]:
    """Idealised top-hat pattern of width `swath_m` (useful as a reference)."""
    xs = np.linspace(-swath_m / 2, swath_m / 2, n_samples)
    w = np.ones_like(xs) / n_samples
    return xs, w
