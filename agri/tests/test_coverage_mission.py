"""Coverage planning, geodesy and ArduPilot mission generation."""
import math

import numpy as np
import pytest
from shapely.geometry import Polygon

from oad.config import load_design
from oad.coverage import best_angle, latency_compensation, plan_coverage
from oad.geo import LocalFrame, haversine_m, meridian_radius, normal_radius
from oad.mission import (CMD_DO_CHANGE_SPEED, CMD_DO_SPRAYER, CMD_NAV_RTL, CMD_NAV_TAKEOFF,
                         CMD_NAV_WAYPOINT, build_spray_mission, plan_to_geojson, read_wpl,
                         write_fence_file)


FIELD = Polygon([(0, 0), (60, 0), (60, 40), (0, 40)])


# ------------------------------------------------------------------ geodesy
def vincenty_inverse(lat1, lon1, lat2, lon2):
    """Independent high-accuracy geodesic distance, to check our tangent plane."""
    a, f = 6378137.0, 1 / 298.257223563
    b = (1 - f) * a
    L = math.radians(lon2 - lon1)
    U1, U2 = math.atan((1 - f) * math.tan(math.radians(lat1))), math.atan((1 - f) * math.tan(math.radians(lat2)))
    sU1, cU1, sU2, cU2 = math.sin(U1), math.cos(U1), math.sin(U2), math.cos(U2)
    lam = L
    for _ in range(200):
        s_l, c_l = math.sin(lam), math.cos(lam)
        sin_s = math.sqrt((cU2 * s_l) ** 2 + (cU1 * sU2 - sU1 * cU2 * c_l) ** 2)
        if sin_s == 0:
            return 0.0
        cos_s = sU1 * sU2 + cU1 * cU2 * c_l
        sigma = math.atan2(sin_s, cos_s)
        sin_al = cU1 * cU2 * s_l / sin_s
        cos2_al = 1 - sin_al ** 2
        cos2sm = cos_s - 2 * sU1 * sU2 / cos2_al if cos2_al != 0 else 0.0
        C = f / 16 * cos2_al * (4 + f * (4 - 3 * cos2_al))
        lam_prev = lam
        lam = L + (1 - C) * f * sin_al * (sigma + C * sin_s *
                                          (cos2sm + C * cos_s * (-1 + 2 * cos2sm ** 2)))
        if abs(lam - lam_prev) < 1e-12:
            break
    u2 = cos2_al * (a ** 2 - b ** 2) / b ** 2
    A = 1 + u2 / 16384 * (4096 + u2 * (-768 + u2 * (320 - 175 * u2)))
    B = u2 / 1024 * (256 + u2 * (-128 + u2 * (74 - 47 * u2)))
    d_sigma = B * sin_s * (cos2sm + B / 4 * (cos_s * (-1 + 2 * cos2sm ** 2) -
                                             B / 6 * cos2sm * (-3 + 4 * sin_s ** 2) *
                                             (-3 + 4 * cos2sm ** 2)))
    return b * A * (sigma - d_sigma)


@pytest.mark.parametrize("lat0", [-35.363261, 0.0, 52.5, -40.0])
def test_enu_matches_geodesic_distance(lat0):
    """The local tangent plane must be good to a few mm over a field."""
    f = LocalFrame(lat0, 149.165230, 0.0)
    for e, n in [(100, 0), (0, 100), (250, 250), (-300, 120)]:
        lat, lon, _ = f.to_wgs84(e, n, 0)
        d = vincenty_inverse(lat0, 149.165230, lat, lon)
        assert d == pytest.approx(math.hypot(e, n), rel=2e-4)


def test_enu_round_trip_is_exact():
    f = LocalFrame(-35.363261, 149.165230, 584)
    for e, n, u in [(0, 0, 0), (123.4, -56.7, 12), (-800, 800, -3)]:
        assert f.to_enu(*f.to_wgs84(e, n, u)) == pytest.approx((e, n, u), abs=1e-6)


def test_radii_of_curvature_ordering():
    """M < N everywhere except at the poles: the Earth is flatter N-S."""
    for lat in (-60, -20, 0, 35, 70):
        assert meridian_radius(lat) <= normal_radius(lat) + 1e-6


def test_haversine_is_a_sphere_approximation():
    """Deliberately documented: haversine on a sphere is ~0.2-0.5 % off the
    ellipsoid, which is why the planner uses the ellipsoidal tangent plane."""
    f = LocalFrame(-35.363261, 149.165230)
    lat, lon, _ = f.to_wgs84(1000, 0, 0)
    assert haversine_m(f.lat0, f.lon0, lat, lon) == pytest.approx(1000, rel=5e-3)


# ----------------------------------------------------------------- coverage
def test_lines_cover_the_sprayable_area():
    plan = plan_coverage(FIELD, 3.0, 0.0, edge_buffer_m=1.0, run_in_m=3.0)
    covered = plan.sprayed_length_m * plan.swath_m
    assert covered >= plan.spray_poly.area * 0.98


def test_lines_stay_inside_the_field():
    """Spray must never start outside the boundary: that is someone else's crop."""
    plan = plan_coverage(FIELD, 3.0, 0.0, edge_buffer_m=1.0, run_in_m=3.0)
    for l in plan.lines:
        for p in (l.spray_on, l.spray_off):
            assert plan.field_poly.buffer(1e-6).contains(
                __import__("shapely").geometry.Point(*p))


def test_run_in_extends_beyond_the_spray_segment():
    plan = plan_coverage(FIELD, 3.0, 0.0, edge_buffer_m=1.0, run_in_m=3.0)
    l = plan.lines[0]
    assert math.dist(l.start, l.spray_on) == pytest.approx(3.0)
    assert math.dist(l.spray_off, l.end) == pytest.approx(3.0)
    assert l.length_m > l.sprayed_length_m


def test_serpentine_alternates_direction():
    plan = plan_coverage(FIELD, 3.0, 0.0, edge_buffer_m=1.0)
    h = [l.heading_deg for l in plan.lines]
    for a, b in zip(h, h[1:]):
        assert abs(abs(a - b) - 180) < 1e-6


def test_no_spray_zone_splits_lines_and_is_respected():
    zone = Polygon([(20, 10), (30, 10), (30, 25), (20, 25)])
    plan = plan_coverage(FIELD, 3.0, 0.0, edge_buffer_m=1.0, no_spray=[zone],
                         no_spray_buffer_m=2.0)
    from shapely.geometry import LineString
    for l in plan.lines:
        seg = LineString([l.spray_on, l.spray_off])
        assert not seg.intersects(zone), "a spray segment crosses the no-spray zone"
    assert len(plan.lines) > len(plan_coverage(FIELD, 3.0, 0.0, edge_buffer_m=1.0).lines)


def test_no_spray_buffer_is_actually_applied():
    zone = Polygon([(20, 10), (30, 10), (30, 25), (20, 25)])
    plan = plan_coverage(FIELD, 3.0, 0.0, edge_buffer_m=1.0, no_spray=[zone],
                         no_spray_buffer_m=2.0)
    from shapely.geometry import LineString
    grown = zone.buffer(1.9)
    for l in plan.lines:
        assert not LineString([l.spray_on, l.spray_off]).intersects(grown)


def test_angle_optimisation_prefers_the_long_axis():
    """A 60x40 field should be driven along its 60 m axis: fewer turns."""
    angle, plan = best_angle(FIELD, 3.0, edge_buffer_m=1.0)
    assert angle % 180 == pytest.approx(0.0, abs=5.0)
    worse = plan_coverage(FIELD, 3.0, 90.0, edge_buffer_m=1.0)
    assert plan.n_turns < worse.n_turns


def test_rotated_plan_has_the_same_area_coverage():
    a = plan_coverage(FIELD, 3.0, 0.0, edge_buffer_m=1.0)
    b = plan_coverage(FIELD, 3.0, 37.0, edge_buffer_m=1.0)
    assert b.sprayed_length_m * 3.0 == pytest.approx(a.sprayed_length_m * 3.0, rel=0.1)


def test_narrower_swath_means_more_lines():
    assert len(plan_coverage(FIELD, 2.0, 0.0).lines) > len(plan_coverage(FIELD, 4.0, 0.0).lines)


def test_summary_numbers_are_self_consistent():
    plan = plan_coverage(FIELD, 3.0, 0.0, edge_buffer_m=1.0)
    s = plan.summary(speed_mps=4.0, rate_lpha=20.0)
    assert s["volume_required_l"] == pytest.approx(s["swath_covered_ha"] * 20.0)
    assert 0 < s["productive_fraction"] <= 1
    assert s["mission_time_s"] > plan.path_length_m / 4.0


def test_latency_compensation_shifts_upstream_and_clamps():
    plan = plan_coverage(FIELD, 3.0, 0.0, edge_buffer_m=1.0, run_in_m=3.0)
    lc = latency_compensation(plan, 4.0, 0.4)           # 1.6 m
    d = math.dist(plan.lines[0].spray_on, lc.lines[0].spray_on)
    assert d == pytest.approx(1.6)
    clamped = latency_compensation(plan, 4.0, 0.4, max_shift_m=1.0)
    assert math.dist(plan.lines[0].spray_on, clamped.lines[0].spray_on) == pytest.approx(1.0)
    # and it must move AGAINST the direction of travel
    l0, c0 = plan.lines[0], lc.lines[0]
    ux = (l0.spray_off[0] - l0.spray_on[0]) / l0.sprayed_length_m
    assert (c0.spray_on[0] - l0.spray_on[0]) * ux < 0


def test_tiny_field_raises_rather_than_returning_nonsense():
    with pytest.raises(ValueError):
        best_angle(Polygon([(0, 0), (1, 0), (1, 1), (0, 1)]), 3.0, edge_buffer_m=1.0)


# ------------------------------------------------------------------ mission
@pytest.fixture
def mission():
    plan = plan_coverage(FIELD, 3.0, 0.0, edge_buffer_m=1.0, run_in_m=3.0)
    frame = LocalFrame(-35.363261, 149.165230, 584)
    return plan, frame, build_spray_mission(plan, frame, alt_m=2.5, spray_speed_mps=4.0,
                                            transit_speed_mps=5.0)


def test_mission_structure(mission):
    plan, _, mb = mission
    items = mb.items
    assert items[0].seq == 0 and items[0].current == 1          # HOME
    assert items[1].command == CMD_NAV_TAKEOFF
    assert items[-1].command == CMD_NAV_RTL
    assert all(items[i].seq == i for i in range(len(items)))
    sprayer = [i for i in items if i.command == CMD_DO_SPRAYER]
    assert len(sprayer) == 2 * len(plan.lines)
    assert [int(i.p1) for i in sprayer] == [1, 0] * len(plan.lines)


def test_sprayer_on_follows_the_spray_on_waypoint(mission):
    """ArduPilot starts a DO command when the PRECEDING nav command completes,
    so DO_SPRAYER(1) must come directly after the spray-on waypoint."""
    _, frame, mb = mission
    items = mb.items
    for i, it in enumerate(items):
        if it.command == CMD_DO_SPRAYER and it.p1 == 1:
            assert items[i - 1].command == CMD_NAV_WAYPOINT
            assert items[i + 1].command == CMD_NAV_WAYPOINT


def test_speed_changes_bracket_each_line(mission):
    _, _, mb = mission
    speeds = [i for i in mb.items if i.command == CMD_DO_CHANGE_SPEED]
    assert speeds[0].p2 == 5.0        # transit to the first line
    assert speeds[1].p2 == 4.0        # spray speed
    assert all(i.p1 == 1 for i in speeds)      # p1 = 1 means ground speed


def test_waypoint_coordinates_round_trip(mission):
    plan, frame, mb = mission
    wps = [i for i in mb.items[2:] if i.command == CMD_NAV_WAYPOINT]
    e, n, _ = frame.to_enu(wps[0].x, wps[0].y, 0)
    assert (e, n) == pytest.approx(plan.lines[0].start, abs=1e-3)


def test_wpl_file_round_trips(tmp_path, mission):
    _, _, mb = mission
    p = mb.write(tmp_path / "m.waypoints")
    assert p.read_text().startswith("QGC WPL 110\n")
    back = read_wpl(p)
    assert len(back) == len(mb.items)
    for a, b in zip(mb.items, back):
        assert (a.seq, a.command, a.frame) == (b.seq, b.command, b.frame)
        assert a.x == pytest.approx(b.x, abs=1e-7)
        assert a.y == pytest.approx(b.y, abs=1e-7)


def test_fence_file_encloses_the_field(tmp_path, mission):
    plan, frame, _ = mission
    poly = list(FIELD.buffer(8.0).exterior.coords)[:-1]
    p = write_fence_file(tmp_path / "f.fen", frame, poly)
    lines = p.read_text().strip().splitlines()
    assert len(lines) == len(poly) + 2          # return point + closed ring
    assert lines[1] == lines[-1]                # ring is closed
    pts = [tuple(float(v) for v in l.split()) for l in lines[1:]]
    enu = [frame.to_enu(lat, lon)[:2] for lat, lon in pts]
    assert Polygon(enu).buffer(1e-9).contains(FIELD)


def test_geojson_is_valid_and_complete(mission):
    plan, frame, _ = mission
    gj = plan_to_geojson(plan, frame)
    kinds = [f["properties"]["kind"] for f in gj["features"]]
    assert kinds.count("field") == 1
    assert kinds.count("line") == len(plan.lines)
    for f in gj["features"]:
        assert f["geometry"]["type"] in ("Polygon", "LineString")
        coords = (f["geometry"]["coordinates"][0] if f["geometry"]["type"] == "Polygon"
                  else f["geometry"]["coordinates"])
        for lon, lat in coords:
            assert -180 <= lon <= 180 and -90 <= lat <= 90
