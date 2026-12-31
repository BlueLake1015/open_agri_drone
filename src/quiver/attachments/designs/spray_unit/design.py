"""Dimensions, masses and hydraulics of the spray unit in one place.

Aircraft coordinates in mm: origin at the airframe centre, +X right, +Y forward,
+Z up. Values marked MEASURE are catalogue or estimated figures. Replace them
with measurements of the real part, then rebuild and rerun the tests.
"""

from dataclasses import dataclass
from math import atan, degrees, radians, tan


@dataclass(frozen=True)
class SprayUnit:
    # Top of the deck. Arrow's interface document gives about -171, but the two CAD
    # halves of the quick release only seat without overlap 4 mm lower.
    mount_z: float = -175.0  # MEASURE

    # 5083/6061 aluminium deck, laser cut
    deck_t: float = 3.0
    deck_x: float = 300.0
    deck_front: float = 76.0
    deck_rear: float = -98.0
    tongue_x: float = 124.0
    tongue_rear: float = -192.0

    # Stackable 5 litre HDPE jerrycan, DIN 51 neck, lying on its side with the
    # neck end facing +X and the neck near the top. MEASURE all three.
    can_x: float = 251.0
    can_y: float = 145.0
    can_z: float = 189.0
    can_centre_y: float = -14.0
    can_pad: float = 2.0  # EPDM foam between deck and can
    can_neck_from_top: float = 45.0  # MEASURE
    strap_x: float = 70.0
    strap_w: float = 25.0

    # Boom: 16x14 mm carbon tube across the aircraft, below the can
    boom_z: float = -400.0
    boom_len: float = 1240.0
    tube_od: float = 16.0
    tube_id: float = 14.0
    post_x: float = 139.0
    # Two pairs near the boom tips. The fans must clear the landing skids
    # (x 258 to 288), which leaves a nozzle either inboard of 173 mm or
    # outboard of 374 mm; this is the best layout in that window and the
    # least sensitive to the fan angle, which nobody has measured. Modelled
    # across-lane variation at a 2.8 m lane, against the old -100/+100 pair:
    #     fan angle   60    70    80    90   100   110 deg
    #     -100/+600  33.6  20.2   8.8   1.9   0.3   2.8 %
    #     -450/+600  21.7  12.9   7.0   2.4   0.3   2.3 %
    # It is also flatter against lane spacing error. MEASURE the fan (sheet 2.5):
    # the angle, not the spacing, is what decides whether any of this holds.
    nozzle_x: tuple = (-600.0, -450.0, 450.0, 600.0)
    nozzle_drop: float = 53.0  # boom axis to nozzle tip. MEASURE
    fan_deg: float = 110.0

    # Hobbywing PUMP 5L, catalogue envelope. MEASURE
    pump_x: float = 123.0
    pump_y: float = 76.0
    pump_z: float = 52.0
    pump_centre_y: float = -143.0
    box_centre_y: float = -140.0

    # Spray control board 88 x 61 mm, src/pcb/spray_pcb
    pcb_x: float = 88.0
    pcb_y: float = 61.0
    box_inner_z: float = 40.0  # leaves 32 mm above the board for plugs and cable bends

    # Operating point
    rate_lpha: float = 20.0
    # 3.5 m/s, not the 4 m/s first drafted: at 4 m/s the four nozzles need
    # 2.82 bar at the pump and the catalogue curve (5 L/min open, 3.5 bar shut
    # off, straight line between them) only reaches 2.56 bar. 3.5 m/s leaves
    # 0.36 bar in hand and happens to match Arrow's WP_SPD. The usable band is
    # 3.4 to 3.8 m/s: below it the fans collapse, above it the pump runs out.
    # MEASURE the real pump curve; a flatter one buys back the speed.
    speed_mps: float = 3.5
    lane_m: float = 2.8
    tank_l: float = 5.0
    nozzle_ref_lpm: float = 0.4  # ISO 01 nozzle at 3 bar
    check_valve_bar: float = 0.5
    line_loss_bar: float = 0.2  # MEASURE
    pump_max_bar: float = 3.5
    pump_free_flow_lpm: float = 5.0

    @property
    def deck_bottom(self):
        return self.mount_z - self.deck_t

    @property
    def can_top(self):
        return self.deck_bottom - self.can_pad

    @property
    def can_bottom(self):
        return self.can_top - self.can_z

    @property
    def nozzle_tip_z(self):
        return self.boom_z - self.nozzle_drop

    @property
    def flow_lpm(self):
        """Total flow for the target rate. 1 L/ha at 1 m width and 1 m/s is 0.006 L/min."""
        return self.rate_lpha * self.lane_m * self.speed_mps * 0.006

    @property
    def nozzle_bar(self):
        return 3.0 * (self.flow_lpm / len(self.nozzle_x) / self.nozzle_ref_lpm) ** 2

    @property
    def pump_bar(self):
        return self.nozzle_bar + self.check_valve_bar + self.line_loss_bar

    @property
    def pump_available_bar(self):
        """Pressure the pump can hold at the working flow, on the catalogue
        straight line from 5 L/min at zero bar to 0 L/min at 3.5 bar."""
        return self.pump_max_bar * (1.0 - self.flow_lpm / self.pump_free_flow_lpm)

    @property
    def pump_margin_bar(self):
        return self.pump_available_bar - self.pump_bar

    @property
    def area_per_tank_ha(self):
        return self.tank_l / self.rate_lpha

    @property
    def minutes_per_tank(self):
        return self.tank_l / self.flow_lpm

    def fan_reach(self, z):
        """Half width of one spray fan at height z, ignoring downwash."""
        return max(0.0, self.nozzle_tip_z - z) * tan(radians(self.fan_deg / 2))

    def altimeter_clear_angle(self, sensor_y=143.0, sensor_z=-148.5):
        """Angle between straight down at the radar altimeter and the can's lower front edge."""
        front = self.can_centre_y + self.can_y / 2
        return degrees(atan((sensor_y - front) / (sensor_z - self.can_bottom)))


DESIGN = SprayUnit()

# Aircraft limits, from docs/Engineering-Reports and the T-03 endurance study
MTOW_KG = 25.0
AIRCRAFT_20AH_KG = 17.21  # weighed take-off mass of flight 107, no payload
ALTIMETER_HALF_BEAM_DEG = 20.5  # NRA15, 41 degree beam from reseller data. MEASURE

# Bought parts and sundries in kg. "source" says how good each figure is.
BOUGHT_KG = {
    "5201 pump": (0.388, "maker's page"),
    "5202 jerrycan": (0.270, "seller's page"),
    "5203 nozzle bodies, four": (0.100, "estimate"),
    "5204 flow meter": (0.040, "estimate"),
    "5205 filter, hose, fittings, cap": (0.170, "estimate"),
    "5301 control board, assembled": (0.070, "estimate"),
    "straps, screws, tether": (0.130, "estimate"),
    "wiring": (0.120, "estimate"),
}
