"""Build ArduPilot missions (QGC WPL 110) and geofences from a coverage plan.

ArduPilot mission semantics that matter here (libraries/AP_Mission/AP_Mission.cpp):

* Commands are either NAV (16 NAV_WAYPOINT, 22 NAV_TAKEOFF, 20 RTL, 21 LAND ...)
  or DO/CONDITION commands.
* `advance_current_nav_cmd()` searches forward from the command that just
  finished; every DO command it passes on the way to the next NAV command is
  started immediately. **A DO command therefore executes the moment the
  preceding waypoint is reached** - which is exactly what a section controller
  needs: put DO_SPRAYER(1) right after the waypoint where spraying must begin.
* A waypoint counts as reached inside WPNAV_RADIUS, so keep that radius small
  (2 m) for spray work and use `coverage.latency_compensation` for the rest.

Commands emitted:
  16  MAV_CMD_NAV_WAYPOINT
  22  MAV_CMD_NAV_TAKEOFF
  20  MAV_CMD_NAV_RETURN_TO_LAUNCH
 178  MAV_CMD_DO_CHANGE_SPEED   (p1=1 ground speed, p2 = m/s)
 216  MAV_CMD_DO_SPRAYER        (p1 = 1 enable / 0 disable)
 183  MAV_CMD_DO_SET_SERVO      (optional direct pump control, p1=ch p2=pwm)
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

from .coverage import CoveragePlan
from .geo import LocalFrame

MAV_FRAME_GLOBAL_RELATIVE_ALT = 3
MAV_FRAME_MISSION = 2
CMD_NAV_WAYPOINT = 16
CMD_NAV_TAKEOFF = 22
CMD_NAV_RTL = 20
CMD_NAV_LAND = 21
CMD_DO_CHANGE_SPEED = 178
CMD_DO_SPRAYER = 216
CMD_DO_SET_SERVO = 183
CMD_CONDITION_DELAY = 112


@dataclass
class MissionItem:
    seq: int
    frame: int
    command: int
    p1: float = 0.0
    p2: float = 0.0
    p3: float = 0.0
    p4: float = 0.0
    x: float = 0.0   # latitude (deg) for global frames
    y: float = 0.0   # longitude (deg)
    z: float = 0.0   # altitude (m, relative to home for frame 3)
    autocontinue: int = 1
    current: int = 0

    def to_wpl(self) -> str:
        return (f"{self.seq}\t{self.current}\t{self.frame}\t{self.command}\t"
                f"{self.p1:.8f}\t{self.p2:.8f}\t{self.p3:.8f}\t{self.p4:.8f}\t"
                f"{self.x:.8f}\t{self.y:.8f}\t{self.z:.6f}\t{self.autocontinue}")


class MissionBuilder:
    def __init__(self, frame: LocalFrame, alt_m: float):
        self.frame = frame
        self.alt = alt_m
        self.items: list[MissionItem] = []

    def _next(self) -> int:
        return len(self.items)

    def home(self, lat: float | None = None, lon: float | None = None, alt_amsl: float | None = None):
        """Item 0 is HOME in an ArduPilot mission file."""
        self.items.append(MissionItem(self._next(), 0, CMD_NAV_WAYPOINT, 0, 0, 0, 0,
                                      lat if lat is not None else self.frame.lat0,
                                      lon if lon is not None else self.frame.lon0,
                                      alt_amsl if alt_amsl is not None else self.frame.alt0,
                                      1, current=1))
        return self

    def takeoff(self, alt_m: float | None = None):
        self.items.append(MissionItem(self._next(), MAV_FRAME_GLOBAL_RELATIVE_ALT, CMD_NAV_TAKEOFF,
                                      0, 0, 0, 0, 0, 0, alt_m or self.alt))
        return self

    def waypoint_enu(self, e: float, n: float, alt_m: float | None = None, delay_s: float = 0.0,
                     accept_radius_m: float = 0.0):
        lat, lon, _ = self.frame.to_wgs84(e, n, 0)
        self.items.append(MissionItem(self._next(), MAV_FRAME_GLOBAL_RELATIVE_ALT, CMD_NAV_WAYPOINT,
                                      delay_s, accept_radius_m, 0, 0, lat, lon, alt_m or self.alt))
        return self

    def sprayer(self, on: bool):
        self.items.append(MissionItem(self._next(), MAV_FRAME_MISSION, CMD_DO_SPRAYER, 1 if on else 0))
        return self

    def set_servo(self, channel: int, pwm: int):
        self.items.append(MissionItem(self._next(), MAV_FRAME_MISSION, CMD_DO_SET_SERVO, channel, pwm))
        return self

    def change_speed(self, speed_mps: float):
        self.items.append(MissionItem(self._next(), MAV_FRAME_MISSION, CMD_DO_CHANGE_SPEED, 1, speed_mps, -1, 0))
        return self

    def rtl(self):
        self.items.append(MissionItem(self._next(), MAV_FRAME_MISSION, CMD_NAV_RTL))
        return self

    def to_wpl(self) -> str:
        return "QGC WPL 110\n" + "\n".join(i.to_wpl() for i in self.items) + "\n"

    def write(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(self.to_wpl())
        return p


def build_spray_mission(plan: CoveragePlan, frame: LocalFrame, *, alt_m: float,
                        spray_speed_mps: float, transit_speed_mps: float,
                        takeoff_alt_m: float | None = None,
                        use_do_sprayer: bool = True) -> MissionBuilder:
    """Turn a coverage plan into a complete AUTO mission.

    Per line:  [transit speed] -> line start -> [spray speed] -> spray-on WP ->
               DO_SPRAYER 1 -> spray-off WP -> DO_SPRAYER 0 -> line end
    """
    mb = MissionBuilder(frame, alt_m).home().takeoff(takeoff_alt_m or alt_m)
    for i, line in enumerate(plan.lines):
        mb.change_speed(transit_speed_mps)
        mb.waypoint_enu(*line.start)
        mb.change_speed(spray_speed_mps)
        mb.waypoint_enu(*line.spray_on)
        if use_do_sprayer:
            mb.sprayer(True)
        mb.waypoint_enu(*line.spray_off)
        if use_do_sprayer:
            mb.sprayer(False)
        mb.waypoint_enu(*line.end)
    mb.change_speed(transit_speed_mps)
    mb.rtl()
    return mb


# ---------------------------------------------------------------------------
# Geofence
# ---------------------------------------------------------------------------
def write_fence_file(path: str | Path, frame: LocalFrame, polygon_enu: Sequence[tuple[float, float]],
                     return_point_enu: tuple[float, float] | None = None) -> Path:
    """Write a Mission Planner `.fen` polygon fence (lat lng per line).

    The first line is the return point, then the polygon, with the first polygon
    point repeated at the end (Mission Planner convention).
    """
    lines = []
    rp = return_point_enu if return_point_enu else (
        sum(p[0] for p in polygon_enu) / len(polygon_enu),
        sum(p[1] for p in polygon_enu) / len(polygon_enu))
    lat, lon, _ = frame.to_wgs84(*rp, 0)
    lines.append(f"{lat:.8f} {lon:.8f}")
    for e, n in list(polygon_enu) + [polygon_enu[0]]:
        lat, lon, _ = frame.to_wgs84(e, n, 0)
        lines.append(f"{lat:.8f} {lon:.8f}")
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(lines) + "\n")
    return p


# ---------------------------------------------------------------------------
# GeoJSON (for QGIS / geojson.io / the HTML report)
# ---------------------------------------------------------------------------
def plan_to_geojson(plan: CoveragePlan, frame: LocalFrame) -> dict:
    def ring(poly):
        return [[list(frame.to_wgs84(x, y, 0)[1::-1]) for x, y in poly.exterior.coords]]

    feats = [{"type": "Feature", "properties": {"kind": "field"},
              "geometry": {"type": "Polygon", "coordinates": ring(plan.field_poly)}}]
    if not plan.spray_poly.is_empty:
        polys = [plan.spray_poly] if plan.spray_poly.geom_type == "Polygon" else list(plan.spray_poly.geoms)
        for p in polys:
            feats.append({"type": "Feature", "properties": {"kind": "spray_area"},
                          "geometry": {"type": "Polygon", "coordinates": ring(p)}})
    for z in plan.no_spray:
        feats.append({"type": "Feature", "properties": {"kind": "no_spray"},
                      "geometry": {"type": "Polygon", "coordinates": ring(z)}})
    for l in plan.lines:
        coords = []
        for pt in (l.start, l.spray_on, l.spray_off, l.end):
            lat, lon, _ = frame.to_wgs84(pt[0], pt[1], 0)
            coords.append([lon, lat])
        feats.append({"type": "Feature",
                      "properties": {"kind": "line", "index": l.index,
                                     "sprayed_m": round(l.sprayed_length_m, 2)},
                      "geometry": {"type": "LineString", "coordinates": coords}})
    return {"type": "FeatureCollection", "features": feats}


def write_geojson(path: str | Path, plan: CoveragePlan, frame: LocalFrame) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(plan_to_geojson(plan, frame), indent=1))
    return p


def read_wpl(path: str | Path) -> list[MissionItem]:
    items = []
    for i, line in enumerate(Path(path).read_text().splitlines()):
        if i == 0:
            if not line.startswith("QGC WPL"):
                raise ValueError("not a QGC WPL file")
            continue
        if not line.strip():
            continue
        f = line.split("\t") if "\t" in line else line.split()
        items.append(MissionItem(int(f[0]), int(f[2]), int(f[3]), *(float(v) for v in f[4:11]),
                                 autocontinue=int(f[11]), current=int(f[1])))
    return items
