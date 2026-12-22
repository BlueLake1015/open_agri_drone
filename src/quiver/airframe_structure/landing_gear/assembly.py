"""BOM 1300 - Landing Gear subassembly.

Four angled legs extending below the lower plate, connected by two
horizontal cross-tubes. Foam sleeves cushion the landing points.

    Front view (not to scale):

            [A]======[A]            Lower plate (Z = -125)
            /          \\           [A] = adapter bolted to plate
            /          \\
            / vertical  \\          21 deg outward tilt
        /      tubes      \\
    =[F][J]====      ====[J][F]=    Horizontal tubes (Z ~ -528)
                                    [J] = tube joint, [F] = foam sleeve

Each leg has three parts stacked along its axis:
    1. An aluminum adapter (1330) bolted to the lower plate
    2. A carbon-fiber vertical tube (1310) angled 21 deg outward
    3. A tube joint (1340) connecting to the horizontal tube

All four legs use the same adapter and the same tube joint. The Fusion v148
master drew the FL and BR ones as mirror images, but each part is symmetric
where it mates: placed with the same signed pose, the one part puts every
bore and bolt hole where the mirror image has it (the adapter's lower-plate
holes and tube clamp, the joint's two tube bores). Only details like the
clamp lever end up on the other side.

The two horizontal cross-tubes (1320) run front-to-back (along Y),
one on each side, connecting the left and right pairs of legs.
Foam sleeves (1350) wrap around the horizontal tubes at each landing
point, near where the legs meet the cross-tubes.

Looking from above, the four legs are at the same Y positions
(+/-123mm) but spread outward in X as they descend:

                (+Y)
                |
        FL ---  |  --- FR        Y = +123
                |
        (-X) --+-- (+X)
                |
        BL ---  |  --- BR        Y = -123
                |

Vendor parts in steps/vendor/:
    1330_main_adapter.step      Aluminum adapter (used 4x)

Parts in steps/:
    1340_tube_joint.step        Tube joint (used 4x)

Generated parts:
    1310 Vertical tube  -- 30mm OD, 1mm wall CF tube, 400mm long (used 4x)
    1320 Horizontal tube -- 30mm OD, 1mm wall CF tube, 500mm long (used 2x)
    1350 Foam sleeve    -- 40mm OD, 30mm ID foam sleeve, 66mm long (used 4x)

Poses are full rigid transforms (see quiver.common.place) from the Fusion
360 v148 master; one pose pattern, signed per corner, places every leg.
"""

from math import cos, dist, radians, sin
from pathlib import Path

from build123d import Compound, Cylinder, Part

from quiver.design import Stock, current
from quiver.common import ALUMINUM, CARBON_FIBER, FOAM, PETG, load_step, place

_DIR = Path(__file__).parent

# Carbon-fiber tube dimensions (shared by vertical and horizontal tubes)
_TUBE_OD = 30        # outer diameter (mm)
_TUBE_WALL = Stock.tube_wall_mm
_VERT_TUBE_LENGTH = 400    # vertical tube length (mm)
_HORIZ_TUBE_LENGTH = 500   # horizontal tube length (mm)

# Leg tilt from vertical (degrees), outward in X (Fusion v148).
_TILT_ANGLE = 21.0

# All four legs sit at the same Y offset from the drone center.
_LEG_Y = 123.0

# X and Z positions along each leg (top to bottom), signed per corner:
# sx for X, sy for Y. For the adapter and joint these place the STEP
# origin; the generated tubes are centered on their origin.
_ADAPTER_X, _ADAPTER_Z = 122.886, -135.7875
_VERT_TUBE_X, _VERT_TUBE_Z = 194.5596, -322.5036
_JOINT_X, _JOINT_Z = 273.4005, -527.8913

# Horizontal tube axis, through the tube joints
_HORIZ_TUBE_X, _HORIZ_TUBE_Z = _JOINT_X, _JOINT_Z

# Corner definitions: (X sign, Y sign)
_CORNERS = [
    ( 1,  1),   # FR -- front right
    (-1,  1),   # FL -- front left
    ( 1, -1),   # BR -- back right
    (-1, -1),   # BL -- back left
]


def _make_tube(length: float, label: str) -> Part:
    """Generate a carbon-fiber tube (hollow cylinder, centered at origin)."""
    outer = Cylinder(radius=_TUBE_OD / 2, height=length)
    design = current.get()
    wall = design.stock.tube_wall_mm if design else _TUBE_WALL
    inner = Cylinder(radius=_TUBE_OD / 2 - wall, height=length)
    tube = outer - inner
    tube.label = label
    return tube


def make_assembly() -> Compound | None:
    """Build the landing gear subassembly from imported STEP files."""
    children = []
    vertical = (_VERT_TUBE_X, _VERT_TUBE_Z)
    joint_center = (_JOINT_X, _JOINT_Z)
    horizontal = (_HORIZ_TUBE_X, _HORIZ_TUBE_Z)
    design = current.get()
    if design and design.seat_adapters:
        from quiver.airframe_structure.plates.assembly import LOWER_PLATE_Z

        # Use a common datum for all four legs. Independently rounded Fusion
        # poses leave a nominally concentric 30 mm tube inside the clamp.
        datum = load_step(_DIR, "1330_main_adapter", vendor=True)
        if datum is None:
            raise ValueError("missing reference adapter")
        place(datum, (_ADAPTER_X, _LEG_Y, _ADAPTER_Z), (0, -_TILT_ANGLE, 90))
        dz = LOWER_PLATE_Z - datum.bounding_box().max.Z
        angle = radians(_TILT_ANGLE)

        def along_leg(length):
            return _ADAPTER_X + length * sin(angle), _ADAPTER_Z + dz - length * cos(angle)

        vertical = along_leg(_VERT_TUBE_LENGTH / 2)
        # Cross-tube axis is 20 mm beyond the end of the vertical tube.
        joint_center = horizontal = along_leg(_VERT_TUBE_LENGTH + 20)
        if max(abs(dz), dist(vertical, (_VERT_TUBE_X, _VERT_TUBE_Z)),
               dist(joint_center, (_JOINT_X, _JOINT_Z))) > 0.0001:
            raise ValueError("landing gear outside the reference seating precision")

    for sx, sy in _CORNERS:
        # Each STEP stands along its own Z axis; rotZ turns it to face the
        # corner, rotY tilts it outward with the leg.
        leg_rot = (0, -sx * _TILT_ANGLE, sx * 90)

        # --- Main adapter (bolted to the lower plate) ---
        adapter = load_step(_DIR, "1330_main_adapter", vendor=True)
        if adapter:
            adapter.color = ALUMINUM
            place(adapter, (sx * _ADAPTER_X, sy * _LEG_Y, _ADAPTER_Z), leg_rot)
            if design and design.seat_adapters:
                place(adapter, (0, 0, dz))
            children.append(adapter)

        # --- Vertical tube (generated, angled outward) ---
        v_tube = _make_tube(_VERT_TUBE_LENGTH, "1310-VerticalTube")
        v_tube.color = CARBON_FIBER
        place(v_tube, (sx * vertical[0], sy * _LEG_Y, vertical[1]), (0, -sx * _TILT_ANGLE, 0))
        children.append(v_tube)

        # --- Tube joint (connects vertical to horizontal tube) ---
        joint = load_step(_DIR, "1340_tube_joint")
        if joint:
            joint.color = PETG
            place(joint, (sx * joint_center[0], sy * _LEG_Y, joint_center[1]), leg_rot)
            children.append(joint)

    # --- Horizontal cross-tubes (generated, running front-to-back) ---
    for sx in [1, -1]:
        h_tube = _make_tube(_HORIZ_TUBE_LENGTH, "1320-HorizontalTube")
        h_tube.color = CARBON_FIBER
        place(h_tube, (sx * horizontal[0], 0, horizontal[1]), (90, 0, 0))  # along Y
        children.append(h_tube)

    # --- Foam sleeves (generated, cushioning at landing points) ---
    # Cylindrical sleeves that wrap around the horizontal tubes near each leg.
    stock = design.stock if design else Stock()
    length = stock.sleeve_length_mm
    centre = (_HORIZ_TUBE_LENGTH - length) / 2
    for sx, sy in _CORNERS:
        foam_outer = Cylinder(radius=stock.sleeve_diameter_mm / 2, height=length)
        foam_inner = Cylinder(radius=_TUBE_OD / 2, height=length)
        foam = foam_outer - foam_inner
        place(foam, (sx * horizontal[0], sy * centre, horizontal[1]), (90, 0, 0))  # along Y
        foam.label = "1350-Foam"
        foam.color = FOAM
        children.append(foam)

    if not children:
        return None
    return Compound(children=children, label="Landing Gear")
