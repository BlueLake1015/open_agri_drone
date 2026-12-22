"""Reconstruct the four bored posts on 2341, retaining the original inclined tabs."""
from hashlib import sha256
from math import dist, isclose, pi

from build123d import GeomType, Plane, Solid, export_brep, import_brep, import_step

from quiver.bores import groups
from quiver.frame import number, outline
from quiver.part_review import single_body

DIGEST = "54e837ad2e78a7ea9769334372b03030184bc3a9c374dc28b15023fd6fd697d2"
DECK = 39.5


def volume(shape):
    # Adaptive integration avoids orientation-sensitive errors on the inclined tabs.
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape.wrapped, props, 1e-9)
    return props.Mass()


def reference(source):
    if sha256(source.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("2341: review the changed base and tabs first")
    body = single_body(import_step(source))
    sites = groups(body)["Z/3.2/6"]
    if len(sites) != 4 or any(abs(s.start.Z-DECK) > 1e-6 for s in sites):
        raise ValueError("2341: unexpected post pattern")
    data = outline(body, "-Z")
    data["holes"] = sorted([[round(s.start.X, 9), round(s.start.Y, 9), 3.2] for s in sites])
    return body, {"-Z": data}


def rebuild(source, sketch, height, target):
    body, base = reference(source)
    if set(sketch) != {"-Z"} or not isinstance(sketch["-Z"], dict):
        raise ValueError("2341: expected the deck sketch")
    sites = sketch["-Z"].get("holes")
    if not isinstance(sites, list) or len(sites) != 4 or number(height) <= 2:
        raise ValueError("2341: four posts taller than the 2 mm base fillets required")
    if sketch["-Z"] != dict(base["-Z"], holes=sites):
        raise ValueError("2341: keep the outline, slots and tabs fixed")
    for i, site in enumerate(sites):
        x, y, d = map(number, site)
        if not 0 < d < 6 or any(dist((x, y), p[:2]) <= 10 for p in sites[:i]):
            raise ValueError("2341: bore or fillet exceeds the post envelope")

    def tools(locations, length, radius=None):
        return [Solid.make_cylinder(radius or d/2, length, Plane((x, y, DECK)))
                for x, y, d in locations]

    original = base["-Z"]["holes"]
    deck = single_body(body.cut(*tools(original, 7, 5.01)).clean())
    # Full base disks must rest on solid stock. Do not bridge a slot.
    for pad in tools(sites, 1, 5):
        common = pad.translate((0, 0, -1)).intersect(deck)
        if not common or not isclose(single_body(common).volume, pi*25, abs_tol=1e-5):
            raise ValueError("2341: unsupported post footprint")
    result = single_body(deck.fuse(*tools(sites, height, 3)).clean())
    edges = [e for e in result.edges() if e.geom_type == GeomType.CIRCLE and e.is_closed
             and abs(e.radius-3) < 1e-6 and abs(e.arc_center.Z-DECK) < 1e-6]
    if len(edges) != 4:
        raise ValueError("2341: post bases intersect adjacent features")
    result = single_body(result.fillet(2, edges))
    result = single_body(result.cut(*tools(sites, height)))
    delta = pi * (sum((9-(d/2)**2)*height for x, y, d in sites) - 4*(9-1.6**2)*6)
    if target.suffix != ".brep" or not export_brep(result, target):
        raise ValueError("2341: BREP export failed")
    for part in (result, single_body(import_brep(target))):
        if (len(part.faces()) != len(body.faces())
                or abs(volume(part) - volume(body) - delta) > 0.005):
            raise ValueError(f"2341: unexpected surface or volume change {len(part.faces())}, {volume(part)-volume(body)-delta}")
        bores = [b for values in groups(part).values() for b in values if b.axis == "Z"]
        for x, y, d in sites:
            matches = [b for b in bores if dist(b.start, (x, y, DECK)) < 1e-5
                       and abs(b.length-height) < 1e-5 and abs(2*b.radius-d) < 1e-5]
            if len(matches) != 1:
                raise ValueError("2341: changed bore after rebuilding")
