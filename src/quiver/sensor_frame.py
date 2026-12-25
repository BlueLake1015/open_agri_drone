"""Independent 2321 sensor bracket with blind sockets, counterbores and three upper lands."""

import json
from pathlib import Path

from build123d import Face, Plane, Solid, Wire

from quiver.bom import REPO_ROOT
from quiver.bores import groups
from quiver.part_review import single_body
from quiver.seating import SUPPORTS, face_level

PROFILE = REPO_ROOT / "profiles/sensor-frame.json"


def model(data):
    limits = {
        "base_thickness_mm": (2.5, 4),
        "back_thickness_mm": (2, 3),
        "rear_socket_depth_mm": (5, 6.5),
        "side_boss_radius_mm": (4, 5.5),
        "foot_bore_mm": (3.8, 4.2),
        "camera_bore_mm": (3.7, 4),
        "camera_relief_radius_mm": (4.5, 5.5),
        "camera_relief_depth_mm": (1.3, 1.9),
    }
    tables = ("altimeter_x_mm", "altimeter_y_mm", "camera_x_mm", "camera_y_mm")
    if set(data) != set(limits) | set(tables) or any(
        type(data[k]) not in (int, float) or not a <= data[k] <= b
        for k, (a, b) in limits.items()
    ):
        raise ValueError("invalid bracket dimensions")
    for k in tables:
        a, b = data[k]
        if not -100 < a < b < 171:
            raise ValueError("check sensor datums")
    t, wall, depth, r, foot, cam, relief, clearance = (data[k] for k in limits)

    def box(x, y, z, w, d, h):
        return Solid.make_box(w, d, h, Plane((x, y, z)))

    def cyl(x, y, z, r, h, axis=(0, 0, 1)):
        return Solid.make_cylinder(r, h, Plane((x, y, z), z_dir=axis))

    base = box(-88, 117, -132, 87, 52, t)
    add = [box(-4, 124, -132, 83, 37, t), box(-82, 134, -132, 161, 16, 6.9)]
    cut = []
    for camera in (False, True):
        key = "camera" if camera else "altimeter"
        for x in data[key + "_x_mm"]:
            for y in data[key + "_y_mm"]:
                h = 6 if camera else (6.8 if x < -50 and y < 130 else 7)
                add.append(cyl(x, y, -132, 4, h))
                cut.append(cyl(x, y, -132, (cam if camera else foot) / 2, 6))
    # The two camera bosses are offset inward from the left-hand hole column.
    for y in (129.999947125317, 154.999947125317):
        cut.append(cyl(41.435847130453, y, -132, relief, clearance))
    for x in (-20, 0, 20, 60):
        cut.extend(
            [
                cyl(x, 142.5, -132, 3, 3.4 if x == 60 else 3.3),
                cyl(x, 142.5, -132, 1.65, 8),
            ]
        )
    outline = [
        (-80, -132),
        (78, -132),
        (119.85, -88),
        (119.85, -76.5),
        (52, -76.5),
        (48, -69.55),
        (-48, -69.55),
        (-52, -76.5),
        (-119.85, -76.5),
        (-119.85, -88),
    ]
    back = Face(Wire.make_polygon([(x, 152.65, y) for x, y in outline], close=True))
    add.append(Solid.extrude(back, (0, -wall, 0)))
    for sign in (-1, 1):
        for z in (-118.05, -74.05):
            x = sign * 43.75
            add.append(cyl(x, 152.65, z, 4.5, 157.643484892508 - 152.65, (0, 1, 0)))
            cut.append(cyl(x, 157.643484892508, z, 2, depth, (0, -1, 0)))
        x = sign * 119.85
        z = -82.237305088445
        add.extend(
            [
                cyl(x, 142.5, z, r, 10, (-sign, 0, 0)),
                box(min(x, x - sign * 10), 142.5, z - r, 10, 10.15, 2 * r),
            ]
        )
        cut.append(cyl(x, 142.5, z, 2, 7, (-sign, 0, 0)))
    result = single_body(base.fuse(*add).clean().cut(*cut).clean())
    for spec in SUPPORTS["2321"]:
        face_level(result.faces(), spec, 1)
    if sum(map(len, groups(result).values())) != 24:
        raise ValueError("incomplete sensor hole pattern")
    return result


if __name__ == "__main__":
    import sys

    from quiver.battery_bay import export

    print(export(model(json.loads(PROFILE.read_text())), Path(sys.argv[1])))
