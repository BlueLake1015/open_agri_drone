#!/usr/bin/env python3
"""End-to-end spray mission: plan -> offline simulation -> ArduPilot SITL -> report.

    python scripts/run_mission.py --field fields/demo_40x24.yaml --out out/demo
    python scripts/run_mission.py --field fields/demo_40x24.yaml --no-sitl   # fast

Field YAML format (local metres; the frame origin is `home`):

    name: demo
    home: {lat: -35.363261, lon: 149.165230, alt: 584}
    boundary: [[0,0],[40,0],[40,24],[0,24]]       # ENU metres, CCW
    no_spray: [[[18,8],[26,8],[26,16],[18,16]]]   # optional obstacles/buffers
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import yaml
from shapely.geometry import Polygon

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from oad.config import load_design                                    # noqa: E402
from oad.coverage import best_angle, latency_compensation, plan_coverage  # noqa: E402
from oad.deposition import pattern_from_design                        # noqa: E402
from oad.geo import LocalFrame                                        # noqa: E402
from oad.logs import analyse_flight, compare                          # noqa: E402
from oad.mission import build_spray_mission, write_fence_file, write_geojson  # noqa: E402
from oad.simulate import SimConfig, simulate_mission                  # noqa: E402
from oad.sitl_model import ardupilot_params                           # noqa: E402
from oad.spray import (NozzleSet, PumpModel, effective_swath, fit_pump_curve,
                       flow_required_lpm, lateral_pattern)            # noqa: E402


def load_field(path: str | Path) -> dict:
    with open(path) as f:
        d = yaml.safe_load(f)
    d["polygon"] = Polygon(d["boundary"])
    d["no_spray_polys"] = [Polygon(p) for p in d.get("no_spray", [])]
    return d


def modelled_pump_fit(design: dict) -> dict:
    """Pump curve from the physical model (stand-in until bench calibration)."""
    noz, pump = NozzleSet.from_design(design), PumpModel.from_design(design)
    lo, hi = design["spray"]["pump_pwm_off"], design["spray"]["pump_pwm_max"]
    pwms = np.linspace(lo, hi, 25)
    flows = [pump.steady_flow((p - lo) / (hi - lo), noz) for p in pwms]
    return fit_pump_curve(pwms, flows)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--field", required=True)
    ap.add_argument("--design", default=None)
    ap.add_argument("--out", default="out/mission")
    ap.add_argument("--angle", type=float, default=None, help="driving angle [deg]; default = optimise")
    ap.add_argument("--controller", choices=["acsprayer", "closed_loop"], default="closed_loop")
    ap.add_argument("--wind", type=float, nargs=2, default=(0.0, 0.0), metavar=("EAST", "NORTH"))
    ap.add_argument("--no-sitl", action="store_true")
    ap.add_argument("--speedup", type=int, default=20)
    ap.add_argument("--cell", type=float, default=0.25, help="deposition grid cell [m]")
    args = ap.parse_args()

    design = load_design(args.design)
    field = load_field(args.field)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    sp, ms = design["spray"], design["mission"]
    frame = LocalFrame(field["home"]["lat"], field["home"]["lon"], field["home"].get("alt", 0.0))

    # ---------------- plan ------------------------------------------------
    kw = dict(edge_buffer_m=ms["edge_buffer_m"], run_in_m=ms["run_in_m"],
              no_spray=field["no_spray_polys"])
    if args.angle is None:
        angle, plan = best_angle(field["polygon"], sp["swath_m"], **kw)
    else:
        angle, plan = args.angle, plan_coverage(field["polygon"], sp["swath_m"], args.angle, **kw)
    plan = latency_compensation(plan, sp["speed_mps"], ms["sprayer_latency_s"],
                                max_shift_m=ms["edge_buffer_m"])
    summary = plan.summary(sp["speed_mps"], sp["target_rate_lpha"])
    print(f"== plan: angle {angle:.0f} deg, {summary['n_lines']} lines, "
          f"{summary['sprayed_length_m']:.0f} m sprayed, {summary['volume_required_l']:.2f} L needed")

    mb = build_spray_mission(plan, frame, alt_m=ms["altitude_m"],
                             spray_speed_mps=sp["speed_mps"],
                             transit_speed_mps=ms["transit_speed_mps"])
    mission_path = mb.write(out / "mission.waypoints")
    write_geojson(out / "plan.geojson", plan, frame)
    write_fence_file(out / "fence.fen", frame,
                     list(field["polygon"].buffer(ms["fence_margin_m"]).exterior.coords)[:-1])

    # ---------------- offline simulation ---------------------------------
    pump_fit = modelled_pump_fit(design)
    sims, sim_metrics_all = {}, {}
    for ctrl in ("acsprayer", "closed_loop"):
        sim = simulate_mission(design, plan,
                               SimConfig(controller=ctrl, wind_mps=tuple(args.wind),
                                         grid_cell_m=args.cell, tank_l=sp["tank_volume_l"]),
                               pump_fit=pump_fit)
        met = sim.grid.metrics(sim.grid.mask_for_polygon(plan.spray_poly), sp["target_rate_lpha"])
        met.update(sim.summary())
        sims[ctrl], sim_metrics_all[ctrl] = sim, met
        print(f"== offline sim ({ctrl:11s}): applied {met['applied_l']:.2f} L, "
              f"mean {met['mean_rate_lpha']:.1f} L/ha ({met['mean_rate_error_pct']:+.1f} %), "
              f"CV {met['cv_pct']:.1f} %, coverage {met['coverage_fraction']*100:.1f} %")
    sim, sim_metrics = sims[args.controller], sim_metrics_all[args.controller]

    results = {
        "design": design["name"],
        "field": field.get("name", Path(args.field).stem),
        "plan": {"angle_deg": angle, **summary},
        "swath_model": {"modelled_effective_swath_m":
                        effective_swath(*lateral_pattern(design))["swath_m"],
                        "configured_swath_m": sp["swath_m"]},
        "offline_sim": sim_metrics_all,
    }

    # ---------------- SITL ------------------------------------------------
    if not args.no_sitl:
        from oad.sitl import DEFAULT_SITL_BIN, run_mission
        if not Path(DEFAULT_SITL_BIN).exists():
            print(f"!! SITL binary missing ({DEFAULT_SITL_BIN}); run scripts/fetch_sitl.sh")
        else:
            params = ardupilot_params(design, for_sitl=True)
            params["SIM_WIND_SPD"] = float(np.hypot(*args.wind))
            params["SIM_WIND_DIR"] = float((np.degrees(np.arctan2(args.wind[0], args.wind[1])) + 180) % 360)
            home = (frame.lat0, frame.lon0, frame.alt0, 0.0)
            print("== running ArduPilot SITL ...")
            base = Path(DEFAULT_SITL_BIN).parent / "copter_base.parm"
            runtime = {"SIM_WIND_SPD": params.pop("SIM_WIND_SPD"),
                       "SIM_WIND_DIR": params.pop("SIM_WIND_DIR")}
            model_json = Path("firmware/ardupilot/sitl/oad_h6.json").resolve()
            rec = run_mission(mb.items, home=home, params=params, workdir=out / "sitl",
                              speedup=args.speedup, alt_m=ms["altitude_m"],
                              # "hexax" selects the hexa-X motor template; the JSON
                              # overrides mass, inertia, battery, drag and the motor
                              # geometry with the numbers from oad.sizing.
                              frame="hexax", model_json=model_json,
                              base_defaults=[base] if base.exists() else [],
                              runtime_params=runtime)
            rec.write_csv(out / "flight.csv")
            (out / "statustext.log").write_text("\n".join(f"{t:8.2f} {s}" for t, s in rec.texts))
            fa = analyse_flight(rec.rows, design, plan, frame, pump_fit=pump_fit, cell_m=args.cell)
            results["sitl"] = fa.metrics
            print(f"== SITL: {fa.metrics['flight_time_s']:.0f} s, "
                  f"applied {fa.metrics['applied_l_from_flow']:.2f} L, "
                  f"mean {fa.metrics['mean_rate_lpha']:.1f} L/ha, CV {fa.metrics['cv_pct']:.1f} %, "
                  f"coverage {fa.metrics['coverage_fraction']*100:.1f} %, "
                  f"xtrack rms {fa.metrics['xtrack_rms_m']:.2f} m")
            # SITL runs ArduPilot's own open-loop AC_Sprayer, so compare it with
            # the offline model of the SAME control law
            print(compare(sim_metrics_all["acsprayer"], fa.metrics))
            np.save(out / "sitl_deposition_lpha.npy", fa.grid.rate_lpha)

    np.save(out / "sim_deposition_lpha.npy", sim.grid.rate_lpha)
    (out / "results.json").write_text(json.dumps(results, indent=2, default=float))
    print(f"== wrote {out}/results.json, {mission_path.name}, plan.geojson, fence.fen")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
