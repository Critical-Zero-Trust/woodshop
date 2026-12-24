#!/usr/bin/env python3.13
"""Grip needed to put a given torque on the road. Standard library only.

Usage: python tire_calc.py '{"torque_ftlb": 500}'    (JSON in, JSON out)

Simple friction physics: no air drag, rolling resistance, rotating inertia,
suspension movement or torque-converter multiplication. It gives the friction
coefficient the tires must supply. It cannot give a tire width.
"""
import json
import sys

if sys.version_info < (3, 13):
    print("error: Python 3.13 or newer is required", file=sys.stderr)
    sys.exit(2)

FTLB_TO_NM = 1.3558179483
G = 9.80665

# Every assumption is an input with a default, and is echoed in the output.
DEFAULTS = {
    "torque_at": "engine",          # "engine", or "axle" (total torque already at the driven axle)
    "gear_ratio": 3.0,              # first gear
    "final_drive": 3.5,
    "driveline_efficiency": 0.85,
    "mass_kg": 1800.0,              # car with driver
    "rear_weight_fraction": 0.50,   # share of weight on the rear wheels at rest
    "cg_height_m": 0.55,
    "wheelbase_m": 2.8,
    "tire_width_mm": 275.0,         # used only to get the radius
    "aspect_pct": 40.0,
    "rim_in": 19.0,
    "loaded_radius_factor": 0.97,   # tire squashes under load
}

# Assumed typical upper limits of friction coefficient on clean, dry asphalt.
# These are rough assumptions, not sourced facts. Test data for a real tire wins.
CLASSES = [(0.9, "all-season"), (1.1, "summer performance"),
           (1.3, "track / semi-slick"), (1.7, "drag radial or slick, prepared surface")]


def tire_class(mu):
    for limit, name in CLASSES:
        if mu <= limit:
            return name
    return "beyond the assumed classes: expect wheelspin unless torque is limited"


def calculate(inputs):
    unknown = set(inputs) - set(DEFAULTS) - {"torque_ftlb"}
    if unknown:
        raise ValueError(f"unknown input: {', '.join(sorted(unknown))}")
    p = {**DEFAULTS, **inputs}
    if "torque_ftlb" not in p:
        raise ValueError("torque_ftlb is required")
    if p["torque_at"] not in ("engine", "axle"):
        raise ValueError("torque_at must be engine or axle")
    for key, value in p.items():
        if key != "torque_at" and not (isinstance(value, (int, float)) and 0 < value < 1e6):
            raise ValueError(f"{key} must be a positive number")
    if p["rear_weight_fraction"] >= 1 or p["driveline_efficiency"] > 1:
        raise ValueError("rear_weight_fraction must be below 1 and driveline_efficiency at most 1")

    diameter_mm = p["rim_in"] * 25.4 + 2 * p["tire_width_mm"] * p["aspect_pct"] / 100
    radius = diameter_mm / 2 / 1000 * p["loaded_radius_factor"]
    torque = p["torque_ftlb"] * FTLB_TO_NM
    if p["torque_at"] == "engine":
        torque *= p["gear_ratio"] * p["final_drive"] * p["driveline_efficiency"]
    force = torque / radius                       # total push at the contact patches
    weight = p["mass_kg"] * G

    # AWD, ideal split: every wheel is used in proportion to the load on it.
    awd_mu = force / weight
    # Rear drive: acceleration moves load to the rear by F*h/L. It cannot exceed the weight.
    transfer = force * p["cg_height_m"] / p["wheelbase_m"]
    rear_load = min(weight, weight * p["rear_weight_fraction"] + transfer)
    rwd_mu = force / rear_load

    return {
        "assumptions": p,
        "wheel_radius_m": round(radius, 4),
        "drive_force_n": round(force, 1),
        "acceleration_g_if_grip_holds": round(force / weight, 3),
        "awd": {"required_mu": round(awd_mu, 3), "assumed_tire_class": tire_class(awd_mu)},
        "two_wheel_rear_drive": {"rear_load_n": round(rear_load, 1), "required_mu": round(rwd_mu, 3),
                                 "assumed_tire_class": tire_class(rwd_mu)},
        "limits": "Friction physics gives no tire width. Tire classes are assumed ranges, not sourced. "
                  "Air drag, rolling resistance, rotating inertia and torque-converter gain are ignored. "
                  "Two-wheel drive means rear-wheel drive here.",
    }


if __name__ == "__main__":
    try:
        data = json.loads(sys.argv[1] if len(sys.argv) > 1 else sys.stdin.read())
        if not isinstance(data, dict):
            raise ValueError("input must be a JSON object")
        print(json.dumps(calculate(data), indent=2))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
