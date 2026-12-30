"""Geodesy helpers: local ENU tangent plane <-> WGS-84.

A spray field is small (< 1 km), so a local tangent plane is accurate to a few
millimetres and is far easier to reason about than geodesic maths. The same
conversion is what ArduPilot's EKF does internally (it keeps an origin and
works in a local NED frame).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

WGS84_A = 6378137.0
WGS84_F = 1 / 298.257223563
WGS84_E2 = WGS84_F * (2 - WGS84_F)


def meridian_radius(lat_deg: float) -> float:
    """Radius of curvature in the meridian (north-south) [m]."""
    s = math.sin(math.radians(lat_deg))
    return WGS84_A * (1 - WGS84_E2) / (1 - WGS84_E2 * s * s) ** 1.5


def normal_radius(lat_deg: float) -> float:
    """Radius of curvature in the prime vertical (east-west) [m]."""
    s = math.sin(math.radians(lat_deg))
    return WGS84_A / math.sqrt(1 - WGS84_E2 * s * s)


@dataclass(frozen=True)
class LocalFrame:
    """East-North-Up plane tangent at (lat0, lon0, alt0)."""
    lat0: float
    lon0: float
    alt0: float = 0.0

    def to_enu(self, lat: float, lon: float, alt: float = 0.0) -> tuple[float, float, float]:
        m = meridian_radius(self.lat0)
        n = normal_radius(self.lat0)
        e = math.radians(lon - self.lon0) * n * math.cos(math.radians(self.lat0))
        nth = math.radians(lat - self.lat0) * m
        return e, nth, alt - self.alt0

    def to_wgs84(self, e: float, n: float, u: float = 0.0) -> tuple[float, float, float]:
        m = meridian_radius(self.lat0)
        nr = normal_radius(self.lat0)
        lat = self.lat0 + math.degrees(n / m)
        lon = self.lon0 + math.degrees(e / (nr * math.cos(math.radians(self.lat0))))
        return lat, lon, self.alt0 + u


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance on a sphere [m] - good enough for cross-checks."""
    r = 6371008.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))
