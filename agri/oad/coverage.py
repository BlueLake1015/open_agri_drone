"""Boustrophedon ("ox-turn") coverage planning for a spray field.

Given a field polygon (local ENU metres), a swath width and a driving angle,
produce parallel spray lines that cover the field, ordered so the vehicle
snakes through them, with:
  * an inward buffer (no spray closer than `edge_buffer` to the boundary),
  * no-spray zones (ponds, houses, beehives, sensitive crops) subtracted,
  * run-in / run-out extensions so the vehicle is at speed and the pump is
    pressurised before the sprayed part of the line starts,
  * explicit spray ON/OFF points placed where the pump must actually change
    state, compensating for the actuation latency.

The algorithm is the standard one used by Fields2Cover and every agricultural
guidance system:
  1. rotate the field so the driving direction is +x,
  2. inset (negative buffer) the polygon,
  3. slice it with lines y = y0 + k*w,
  4. intersect each line with the polygon -> one or more segments,
  5. order segments (serpentine), alternate direction,
  6. rotate everything back.

`best_angle()` sweeps the driving angle and picks the one that minimises the
number of turns (equivalently the total non-productive distance).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable, Sequence

import numpy as np
from shapely import affinity
from shapely.geometry import LineString, MultiLineString, MultiPolygon, Point, Polygon
from shapely.ops import unary_union


# ---------------------------------------------------------------------------
@dataclass
class SprayLine:
    """One pass: fly from `start` to `end`, spray between `on` and `off`."""
    index: int
    start: tuple[float, float]
    end: tuple[float, float]
    spray_on: tuple[float, float]
    spray_off: tuple[float, float]

    @property
    def heading_deg(self) -> float:
        return math.degrees(math.atan2(self.end[1] - self.start[1], self.end[0] - self.start[0]))

    @property
    def length_m(self) -> float:
        return math.hypot(self.end[0] - self.start[0], self.end[1] - self.start[1])

    @property
    def sprayed_length_m(self) -> float:
        return math.hypot(self.spray_off[0] - self.spray_on[0], self.spray_off[1] - self.spray_on[1])


@dataclass
class CoveragePlan:
    lines: list[SprayLine]
    swath_m: float
    angle_deg: float
    field_poly: Polygon
    spray_poly: Polygon
    no_spray: list[Polygon] = field(default_factory=list)

    @property
    def sprayed_length_m(self) -> float:
        return sum(l.sprayed_length_m for l in self.lines)

    @property
    def path_length_m(self) -> float:
        """Total flown distance including turns (straight-line turn estimate)."""
        total = 0.0
        prev_end = None
        for l in self.lines:
            if prev_end is not None:
                total += math.dist(prev_end, l.start)
            total += l.length_m
            prev_end = l.end
        return total

    @property
    def n_turns(self) -> int:
        return max(0, len(self.lines) - 1)

    def summary(self, speed_mps: float, rate_lpha: float, turn_time_s: float = 6.0) -> dict:
        area_ha = self.field_poly.area / 10000
        spray_area_ha = self.spray_poly.area / 10000
        swath_area_ha = self.sprayed_length_m * self.swath_m / 10000
        t_lines = self.path_length_m / speed_mps
        t_total = t_lines + self.n_turns * turn_time_s
        volume_l = swath_area_ha * rate_lpha
        return {
            "field_area_ha": area_ha,
            "sprayable_area_ha": spray_area_ha,
            "swath_covered_ha": swath_area_ha,
            "overlap_ratio": swath_area_ha / spray_area_ha if spray_area_ha else float("nan"),
            "n_lines": len(self.lines),
            "n_turns": self.n_turns,
            "sprayed_length_m": self.sprayed_length_m,
            "path_length_m": self.path_length_m,
            "productive_fraction": self.sprayed_length_m / self.path_length_m if self.path_length_m else 0.0,
            "mission_time_s": t_total,
            "volume_required_l": volume_l,
            "work_rate_ha_per_h": spray_area_ha / (t_total / 3600) if t_total else float("nan"),
        }


# ---------------------------------------------------------------------------
def _as_polygon(poly: Polygon | Sequence[tuple[float, float]]) -> Polygon:
    return poly if isinstance(poly, Polygon) else Polygon(poly)


def plan_coverage(field_poly: Polygon | Sequence[tuple[float, float]],
                  swath_m: float,
                  angle_deg: float = 0.0,
                  edge_buffer_m: float = 1.0,
                  run_in_m: float = 3.0,
                  no_spray: Iterable[Polygon] | None = None,
                  no_spray_buffer_m: float = 2.0,
                  min_segment_m: float = 1.0,
                  serpentine: bool = True) -> CoveragePlan:
    """Plan parallel spray lines at *angle_deg* (0 = +x = East)."""
    poly = _as_polygon(field_poly)
    if not poly.is_valid:
        poly = poly.buffer(0)
    spray_area = poly.buffer(-edge_buffer_m)
    blocks = [p.buffer(no_spray_buffer_m) for p in (no_spray or [])]
    if blocks:
        spray_area = spray_area.difference(unary_union(blocks))
    if spray_area.is_empty:
        return CoveragePlan([], swath_m, angle_deg, poly, Polygon(), list(no_spray or []))

    # work in a rotated frame where the driving direction is +x
    rot = affinity.rotate(spray_area, -angle_deg, origin=(0, 0), use_radians=False)
    minx, miny, maxx, maxy = rot.bounds
    # centre the swath pattern on the region so both edges get equal treatment
    span = maxy - miny
    n = max(1, int(math.ceil(span / swath_m)))
    y0 = (miny + maxy) / 2 - (n - 1) * swath_m / 2

    segments: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for k in range(n):
        y = y0 + k * swath_m
        cut = LineString([(minx - 10, y), (maxx + 10, y)]).intersection(rot)
        parts: list[LineString] = []
        if cut.is_empty:
            continue
        if isinstance(cut, LineString):
            parts = [cut]
        elif isinstance(cut, MultiLineString):
            parts = list(cut.geoms)
        else:  # GeometryCollection with stray points
            parts = [g for g in getattr(cut, "geoms", []) if isinstance(g, LineString)]
        row = []
        for p in parts:
            if p.length < min_segment_m:
                continue
            (x1, y1), (x2, y2) = list(p.coords)[0], list(p.coords)[-1]
            if x1 > x2:
                (x1, y1), (x2, y2) = (x2, y2), (x1, y1)
            # A cutting line that runs exactly along the polygon boundary (which
            # happens when a no-spray buffer is tangent to the swath line) comes
            # back from shapely as part of the intersection even though it is
            # outside the area. Keep only segments whose middle is really inside.
            mid = Point((x1 + x2) / 2, (y1 + y2) / 2)
            if not rot.buffer(-1e-6).contains(mid):
                continue
            row.append(((x1, y1), (x2, y2)))
        row.sort(key=lambda s: s[0][0])
        segments.append(row)  # type: ignore[arg-type]

    # serpentine ordering: flip every other swath line, and within a line keep
    # the travel direction consistent with the flip
    lines: list[SprayLine] = []
    idx = 0
    flip = False
    for row in segments:
        ordered = list(reversed(row)) if (serpentine and flip) else row
        for seg in ordered:
            a, b = seg
            if serpentine and flip:
                a, b = b, a
            d = math.dist(a, b)
            ux, uy = (b[0] - a[0]) / d, (b[1] - a[1]) / d
            start = (a[0] - ux * run_in_m, a[1] - uy * run_in_m)
            end = (b[0] + ux * run_in_m, b[1] + uy * run_in_m)
            lines.append(SprayLine(idx, start, end, a, b))
            idx += 1
        if serpentine and row:
            flip = not flip

    # rotate back
    def unrot(p: tuple[float, float]) -> tuple[float, float]:
        c, s = math.cos(math.radians(angle_deg)), math.sin(math.radians(angle_deg))
        return (p[0] * c - p[1] * s, p[0] * s + p[1] * c)

    lines = [SprayLine(l.index, unrot(l.start), unrot(l.end), unrot(l.spray_on), unrot(l.spray_off))
             for l in lines]
    spray_back = affinity.rotate(spray_area, angle_deg, origin=(0, 0))
    return CoveragePlan(lines, swath_m, angle_deg, poly, spray_back, list(no_spray or []))


def best_angle(field_poly: Polygon | Sequence[tuple[float, float]], swath_m: float,
               step_deg: float = 5.0, **kwargs) -> tuple[float, CoveragePlan]:
    """Sweep the driving angle and keep the plan with the least non-productive
    distance (turns dominate the cost on small fields)."""
    best: tuple[float, CoveragePlan] | None = None
    best_cost = math.inf
    for a in np.arange(0.0, 180.0, step_deg):
        plan = plan_coverage(field_poly, swath_m, float(a), **kwargs)
        if not plan.lines:
            continue
        cost = plan.path_length_m - plan.sprayed_length_m + 8.0 * plan.n_turns
        if cost < best_cost:
            best_cost, best = cost, (float(a), plan)
    if best is None:
        raise ValueError("no coverage lines produced - field too small for this swath")
    return best


def latency_compensation(plan: CoveragePlan, speed_mps: float, latency_s: float,
                         max_shift_m: float | None = None) -> CoveragePlan:
    """Move each spray-ON point upstream by v*latency so liquid starts landing
    at the intended line start (and ON->OFF likewise, so the tail is not over-sprayed).

    This is exactly the "look-ahead" that section controllers in ground sprayers
    apply; on a drone the dominant term is pump spin-up plus hose fill time.

    The shift is clamped to `max_shift_m` (default: the edge buffer used when the
    plan was made, if known). Without a clamp a long latency at high speed would
    start the pump *outside* the field boundary. Clamping trades a short
    under-dosed strip at the start of each line for zero overspray - which is the
    right trade whenever there is a neighbour, a watercourse or a road nearby.
    """
    d = speed_mps * latency_s
    if max_shift_m is not None:
        d = min(d, max_shift_m)
    out = []
    for l in plan.lines:
        ux = l.spray_off[0] - l.spray_on[0]
        uy = l.spray_off[1] - l.spray_on[1]
        n = math.hypot(ux, uy)
        if n == 0:
            out.append(l)
            continue
        ux, uy = ux / n, uy / n
        on = (l.spray_on[0] - ux * d, l.spray_on[1] - uy * d)
        off = (l.spray_off[0] - ux * d, l.spray_off[1] - uy * d)
        out.append(SprayLine(l.index, l.start, l.end, on, off))
    return CoveragePlan(out, plan.swath_m, plan.angle_deg, plan.field_poly, plan.spray_poly, plan.no_spray)
