"""Locate the four vertical cap holes on the installed LiDAR and screen the documented stack."""

from math import hypot

from build123d import GeomType, Plane, Solid

from quiver.board_fit import common_volume
from quiver.exit_paths import ROOT
from quiver.network_review import read


def axes(part, radius):
    for i, solid in enumerate(part.solids()):
        for face in solid.faces():
            if face.geom_type != GeomType.CYLINDER or abs(face.radius - radius) > 1e-6:
                continue
            axis = face.axis_of_rotation
            if abs(axis.direction.Z) < 0.999999:
                continue
            b = face.bounding_box()
            yield i, axis.position.X, axis.position.Y, b.min.Z, b.max.Z


def measure(cap, sensor):
    holes = list(axes(cap, 1.65))
    receiver = list(axes(sensor, 1.5))
    for seat in read(ROOT / "offline/seats.csv"):
        if seat["part"] != "2412" or seat["axis"] != "Z":
            continue
        x, y = (float(seat[k + "_mm"]) for k in "xy")
        ((_, cx, cy, lo, hi),) = [v for v in holes if hypot(v[1] - x, v[2] - y) < 0.01]
        ((index, sx, sy, base, top),) = [
            v for v in receiver if hypot(v[1] - x, v[2] - y) < 0.01
        ]
        if abs(hi - base) > 1e-5 or abs(hi - lo - 4.65) > 1e-5:
            raise ValueError("unexpected cap stack")

        def cylinder(r, z, h, cx=cx, cy=cy):
            return Solid.make_cylinder(r, h, Plane((cx, cy, z)))

        for washer in (0.4, 0.5, 0.6):
            end = lo - washer + 8
            shaft = cylinder(1.5, lo - washer, 8)
            ring = cylinder(3, lo - washer, washer).cut(
                cylinder(1.6, lo - washer, washer)
            )
            yield {
                "feature": seat["feature"],
                "x_mm": round(cx, 6),
                "y_mm": round(cy, 6),
                "sensor_solid": index,
                "offset_mm": round(hypot(cx - sx, cy - sy), 8),
                "cap_mm": round(hi - lo, 6),
                "sensor_cylinder_mm": round(top - base, 6),
                "washer_mm": washer,
                "reach_mm": round(end - base, 6),
                "cap_shaft_mm3": round(common_volume(cap, shaft), 7),
                "cap_washer_mm3": round(common_volume(cap, ring), 7),
                "sensor_shaft_mm3": round(
                    common_volume(sensor.solids()[index], shaft), 7
                ),
                "insert_excess_mm": round(5.7 - (hi - lo), 6),
            }
