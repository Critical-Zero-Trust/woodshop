#!/usr/bin/env python3.13
"""Checks tire_calc.py against hand-computed values.

Hand working, 500 ft-lb at the engine, default inputs:
  torque  500 * 1.3558179483 = 677.909 N*m; * 3.0 * 3.5 * 0.85 = 6050.34 N*m at the axle
  radius  (19 * 25.4 + 2 * 275 * 0.40) / 2 = 351.3 mm; * 0.97 = 0.340761 m
  force   6050.34 / 0.340761 = 17755.4 N
  weight  1800 * 9.80665 = 17651.97 N
  AWD     17755.4 / 17651.97 = 1.006
  RWD     rear load 8825.99 + 17755.4 * 0.55 / 2.8 = 12313.7 N; 17755.4 / 12313.7 = 1.442
Same torque already at the axle:
  force   677.909 / 0.340761 = 1989.4 N; AWD 1989.4 / 17651.97 = 0.113
  RWD     rear load 8825.99 + 390.8 = 9216.8 N; 1989.4 / 9216.8 = 0.216

TIRE_CALC_PATH points the same checks at another copy of the calculator.
"""
import importlib.util
import os
import unittest
from pathlib import Path

PATH = Path(os.environ.get("TIRE_CALC_PATH", Path(__file__).with_name("tire_calc.py")))
spec = importlib.util.spec_from_file_location("tire_calc_under_test", PATH)
calc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(calc)


class TireCalc(unittest.TestCase):
    def check(self, inputs, force, awd, rwd):
        r = calc.calculate(inputs)
        self.assertAlmostEqual(r["drive_force_n"], force, delta=0.5)
        self.assertAlmostEqual(r["awd"]["required_mu"], awd, delta=0.001)
        self.assertAlmostEqual(r["two_wheel_rear_drive"]["required_mu"], rwd, delta=0.001)

    def test_engine_torque(self):
        self.check({"torque_ftlb": 500}, 17755.4, 1.006, 1.442)

    def test_axle_torque(self):
        self.check({"torque_ftlb": 500, "torque_at": "axle"}, 1989.4, 0.113, 0.216)

    def test_rear_load_never_exceeds_weight(self):
        r = calc.calculate({"torque_ftlb": 5000})
        self.assertEqual(r["two_wheel_rear_drive"]["required_mu"], r["awd"]["required_mu"])

    def test_bad_input_is_refused(self):
        for bad in ({}, {"torque_ftlb": -1}, {"torque_ftlb": 500, "torque_at": "wheel"},
                    {"torque_ftlb": 500, "colour": 1}):
            with self.assertRaises(ValueError):
                calc.calculate(bad)


if __name__ == "__main__":
    print("checking:", PATH.name)
    unittest.main(verbosity=2)
