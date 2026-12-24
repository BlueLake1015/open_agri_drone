"""Airframe assembly with elastic fasteners, radial arms and a supported landing frame."""

from collections import defaultdict

import numpy as np

from quiver.airframe_structure.landing_gear import assembly as gear
from quiver.airframe_structure.motor_arm import assembly as arm
from quiver.design import FRAME_BEAMS, Stock


def beam(length, young, inertia, linear_mass):
    """Euler-Bernoulli stiffness and consistent mass in [w1, slope1, w2, slope2]."""
    l2 = length**2
    k = (
        young
        * inertia
        / length**3
        * np.array(
            [
                [12, 6 * length, -12, 6 * length],
                [6 * length, 4 * l2, -6 * length, 2 * l2],
                [-12, -6 * length, 12, -6 * length],
                [6 * length, 2 * l2, -6 * length, 4 * l2],
            ]
        )
    )
    m = (
        linear_mass
        * length
        / 420
        * np.array(
            [
                [156, 22 * length, 54, -13 * length],
                [22 * length, 4 * l2, 13 * length, -3 * l2],
                [54, 13 * length, 156, -22 * length],
                [-13 * length, -3 * l2, -22 * length, 4 * l2],
            ]
        )
    )
    return k, m


def tube(wall):
    if not 0 < wall < 15:
        raise ValueError("invalid tube wall")
    return (
        np.pi * (15**2 - (15 - wall) ** 2),
        np.pi / 4 * (15**4 - (15 - wall) ** 4),
        15,
    )


def box(key):
    width, height = (30, 100) if key == "1221" else (40, 40)
    t = FRAME_BEAMS[key]
    return (
        width * height - (width - 2 * t) * (height - 2 * t),
        (width * height**3 - (width - 2 * t) * (height - 2 * t) ** 3) / 12,
        height / 2,
    )


class Frame:
    def __init__(self, parts, settings, *, include_bay=True):
        from scipy.linalg import block_diag

        self.parts = parts
        self.settings = settings
        self.names = []
        self.indices = {}
        self.xy = {}
        self.segments = []
        self.links = []
        self.axial = []
        self.torsion = []
        self.loads = {}
        for part in parts:
            self.indices[part.key] = slice(
                len(self.names), len(self.names) + len(part.names)
            )
            for name, xy in zip(part.names, part.xy):
                self.xy[self.node(part.key + "." + name)] = xy
        n = len(self.names)
        self.core()
        self.tubes()
        if include_bay:
            self.bay()
        if len(self.links) != (124 if include_bay else 114):
            raise ValueError("unexpected frame joint count")
        self.eye = np.eye(len(self.names))
        self.k, self.m, self.h = [np.zeros_like(self.eye) for _ in range(3)]
        for a, attr in [(self.k, "stiffness"), (self.m, "inertia"), (self.h, "heat")]:
            a[:n, :n] = block_diag(*(getattr(p, attr) for p in parts))
        self.bending = []
        for label, rows, length, section, mat, thermal in self.segments:
            area, inertia, radius = section
            props = settings[mat]
            k, m = beam(
                length,
                props["young_mpa"],
                inertia,
                area * props["density_kg_m3"] * 1e-12,
            )
            transform = self.matrix(rows)
            self.k += transform.T @ k @ transform
            self.m += transform.T @ m @ transform
            self.bending.append((label, (k @ transform)[[1, 3]] * radius / inertia))
            line = self.matrix([thermal])[0]
            self.h += np.outer(line, line) * (props["w_mk"] * area * 1e-3 / length)
        for label, ends, length, area in self.axial:
            transform = self.matrix(ends)
            a = transform[1] - transform[0]
            mat = settings["tube"]
            self.k += np.outer(a, a) * (mat["young_mpa"] * area / length)
            self.m += (
                transform.T
                @ np.array([[2, 1], [1, 2]])
                @ transform
                * (mat["density_kg_m3"] * area * length * 1e-12 / 6)
            )
            self.bending.append((label, a[None, :] * mat["young_mpa"] / length))
        for row, stiffness in self.torsion:
            a = self.matrix([row])[0]
            self.k += np.outer(a, a) * stiffness
        self.joints = self.matrix([r for r, _ in self.links])
        self.contacts = self.matrix([r for _, r in self.links])

    def node(self, name):
        i = len(self.names)
        self.names.append(name)
        return i

    def matrix(self, rows):
        result = np.zeros((len(rows), len(self.names)))
        for i, row in enumerate(rows):
            for j, value in row.items():
                result[i, j] = value
        return result

    def link(self, i, j=None, slopes=None):
        row = {i: 1}
        if j is not None:
            row[j] = -1
        self.links.append(({**row, **(slopes or {})}, row))

    def line(self, name, p, q, length, section, material):
        a, b = p
        c, d = q
        self.segments.append(
            (
                name,
                [{a: 1}, {b: 1}, {c: 1}, {d: 1}],
                length,
                section,
                material,
                {a: 1, c: -1},
            )
        )

    def core(self):
        groups = defaultdict(lambda: defaultdict(list))
        for i in self.xy:
            name = self.names[i].split(".", 1)[1]
            if name.startswith("beam"):
                groups[name[:5]][name].append(i)
        if sorted(map(len, groups.values())) != [3, 3, 5, 5, 7]:
            raise ValueError("incomplete beam pattern")
        for group, ports in groups.items():
            previous, last = None, None
            section = box(
                {"1": "1211", "2": "1212", "3": "1212", "4": "1221", "5": "1221"}[
                    group[-1]
                ]
            )
            for name, sites in sorted(
                ports.items(), key=lambda item: tuple(self.xy[item[1][0]].round(3))
            ):
                a, b = sites
                if np.linalg.norm(self.xy[a] - self.xy[b]) > 0.001:
                    raise ValueError("rivet axis mismatch")
                point = self.node(name), self.node(name + ".s")
                self.link(a, point[0])
                self.link(b, point[0])
                if previous:
                    length = np.linalg.norm(self.xy[a] - last)
                    if not 39.99 < length < 45.01:
                        raise ValueError("unexpected beam spacing")
                    self.line(group, previous, point, length, section, "plate")
                previous, last = point, self.xy[a]

    def tubes(self):
        section = tube(self.settings["tube_wall_mm"])
        tips = []
        for sx in (-1, 1):
            joints = {}
            for sy in (-1, 1):
                corner = ("F" if sy > 0 else "B") + ("R" if sx > 0 else "L")
                direction = np.array([sx, sy]) / np.sqrt(2)
                root = direction * np.sqrt(2) * arm._TUBE_OFFSET
                z, s, r = [self.node(corner + k) for k in ("", "-slope", "-roll")]
                # Rigid connector plane out to the tube datum.
                leg = np.array([sx * gear._ADAPTER_X, sy * gear._LEG_Y])
                a, b, c = [self.node(corner + k) for k in ("-adapter", "-dx", "-dy")]
                for i, xy in self.xy.items():
                    if not (xy * [sx, sy] > 0).all():
                        continue
                    if ".arm" in self.names[i]:
                        self.link(
                            i,
                            z,
                            {
                                s: -(xy - root) @ direction,
                                r: -(xy - root) @ [-direction[1], direction[0]],
                            },
                        )
                    if ".foot" in self.names[i]:
                        self.link(i, a, {b: leg[0] - xy[0], c: leg[1] - xy[1]})
                last = z, s
                for j in range(4):
                    nxt = self.node(f"{corner}-{j}"), self.node(f"{corner}-{j}s")
                    self.line(
                        "arm" + corner, last, nxt, arm._TUBE_LENGTH / 4, section, "tube"
                    )
                    last = nxt
                tips.append(last[0])
                # XZ bending plane, horizontal motion restrained at the adapter.
                # Continue the leg centerline to the two idealized joint origins.
                x, w, t, u = [
                    self.node(corner + k) for k in ("-x", "-skid", "-pitch", "-s")
                ]
                dx = sx * (gear._JOINT_X - gear._ADAPTER_X)
                dz = gear._JOINT_Z - gear._ADAPTER_Z
                length = np.hypot(dx, dz)
                i, j = dx / length, dz / length
                self.segments.append(
                    (
                        "leg" + corner,
                        [{a: i}, {b: 1}, {x: -j, w: i}, {t: 1}],
                        length,
                        section,
                        "tube",
                        {a: 1, w: -1},
                    )
                )
                self.axial.append(
                    ("axial" + corner, [{a: j}, {x: i, w: j}], length, section[0])
                )
                # The adapter's Y slope is connected by an effective rotational spring.
                props = self.settings["tube"]
                gj = props["young_mpa"] * section[1] / (1 + props["nu"])
                self.torsion.append(({c: 1, u: -1}, gj / length))
                joints[sy] = w, u, t
            span = (gear._HORIZ_TUBE_LENGTH - Stock.sleeve_length_mm) / 2
            start, y0 = None, None
            for y in (-span, -gear._LEG_Y, gear._LEG_Y, span):
                if abs(y) == span:
                    end = [self.node(f"support{sx}/{y}/{k}") for k in range(3)]
                    self.link(end[0])
                else:
                    end = joints[np.sign(y)]
                if start:
                    self.line(
                        "skid" + str(sx), start[:2], end[:2], y - y0, section, "tube"
                    )
                    self.torsion.append(({start[2]: 1, end[2]: -1}, gj / (y - y0)))
                start, y0 = end, y
        self.loads["arms"] = {i: 0.25 for i in tips}
        self.loads["FR"] = {tips[-1]: 1}

    def bay(self):
        for prefix, first, second, count in [
            ("base", "1112", "2312", 3),
            ("pcb", "2312", "3320", 3),
            ("lid", "2312", "2313", 4),
        ]:
            sites = [
                i for i in self.xy if self.names[i].startswith(first + "." + prefix)
            ]
            if len(sites) != count:
                raise ValueError(f"{prefix} links missing")
            for i in sites:
                j = self.names.index(second + self.names[i][4:])
                if np.linalg.norm(self.xy[i] - self.xy[j]) > 0.101:
                    raise ValueError("bay alignment changed")
                self.link(i, j)
        for name, site in [
            ("floor", "2312.floor"),
            ("tab", "2313.tab"),
            ("J9", "3320.guide-38"),
            ("J10", "3320.guide38"),
        ]:
            self.loads[name] = {self.names.index(site): 1}
