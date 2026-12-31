"""Planar additive features in the local STEP axes of eight printed PT3 bodies."""
from copy import deepcopy
from math import hypot, isclose
from build123d import Face, Wire, GeomType, Plane, SkipClean, Solid, Vector

from quiver.fit.board import common_volume
from quiver.bores import groups, expected_rims, verify_rims
from quiver.fit.clearance import dimensions
from quiver.review.part import single_body


def validate(spec):
    if (not isinstance(spec, dict) or set(spec) not in ({"axis","center","size"},
            {"axis","center","profile","depth","operation"})
            or spec["axis"] not in ("+X","-X","+Y","-Y","+Z","-Z")):
        raise ValueError("pad needs an axis, center and size")
    dimensions(spec["center"], (3,))
    if "profile" in spec:
        points = spec["profile"]
        dimensions([spec["depth"]], (1,))
        if (spec["operation"] not in ("pocket","boss") or not 0 < spec["depth"] <= 400
                or not isinstance(points,list) or not 3 <= len(points) <= 128):
            raise ValueError("invalid extrusion")
        for pt in points:
            dimensions(pt,(2,))
            if hypot(*pt)>200:
                raise ValueError("point outside feature envelope")
        if len(set(map(tuple,points)))!=len(points):
            raise ValueError("duplicate polygon vertices")
        return
    dimensions(spec["size"], (2,3))
    if min(spec["size"]) <= 0 or max(spec["size"]) > 400:
        raise ValueError("invalid pad size")


def add(body, spec):
    validate(spec)
    axis, origin, size = spec["axis"], Vector(*spec["center"]), spec.get("size")
    normal = Vector(*[int(axis[1] == char) for char in "XYZ"])*(1 if axis[0] == "+" else -1)
    # Cover the full footprint by a disk on one plane, without touching an edge or hole.
    radius = hypot(*size[:-1])/2 if size else max(hypot(*p) for p in spec["profile"])
    faces = [f for f in body.faces() if f.geom_type == GeomType.PLANE and
             f.normal_at().dot(normal) > 1-1e-12 and f.distance_to(origin) < 1e-7]
    if len(faces) != 1 or min(e.distance_to(origin) for e in faces[0].edges()) <= radius + 1e-5:
        raise ValueError("pad requires a full planar base inside one face")
    x = Vector(0,1,0) if axis[1] == "X" else Vector(1,0,0)
    if size is None:
        y = normal.cross(x)
        points = [origin + x*a + y*b for a,b in spec["profile"]]
        face = Face(Wire.make_polygon(points, close=True))
        if not face.is_valid or face.area < 1e-6:
            raise ValueError("invalid outline")
        inward = spec["operation"] == "pocket"
        feature = Solid.extrude(face,normal*spec["depth"]*(-1 if inward else 1))
        if not feature.is_valid:
            raise ValueError("invalid prism")
        if inward:
            if not isclose(common_volume(deepcopy(body),deepcopy(feature)),feature.volume,
                           rel_tol=1e-7,abs_tol=1e-8):
                raise ValueError("pocket crosses a wall or cavity")
            with SkipClean():
                revised = single_body(body.cut(feature))
            verify_rims(revised,expected_rims(groups(body),{}))
            floor = face.translate(normal*(-spec["depth"]))
            if (common_volume(deepcopy(revised),deepcopy(feature))>1e-6
                    or not any(abs(f.area-floor.area)<1e-6 and
                               (f.center()-floor.center()).length<1e-6 for f in revised.faces())):
                raise ValueError("missing pocket floor")
            return revised, -feature.volume
    elif len(size) == 2:
        feature = Solid.make_cylinder(radius, size[1], Plane(origin, x_dir=x, z_dir=normal))
    else:
        start = origin - x*(size[0]/2) - normal.cross(x)*(size[1]/2)
        feature = Solid.make_box(*size, Plane(start, x_dir=x, z_dir=normal))
    if common_volume(deepcopy(body), deepcopy(feature)) > 1e-6:
        raise ValueError("pad collides with existing geometry")
    rims = expected_rims(groups(body), {})
    with SkipClean():
        result = single_body(body.fuse(feature))
    verify_rims(result, rims)
    if not isclose(common_volume(deepcopy(result), deepcopy(feature)), feature.volume,
                   rel_tol=1e-6, abs_tol=1e-7):
        raise ValueError("incomplete pad union")
    return result, feature.volume
