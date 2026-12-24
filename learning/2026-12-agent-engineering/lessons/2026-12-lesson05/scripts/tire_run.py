"""Runs tire_calc.py with the Python of a separate venv. Shared by both front ends."""
import json
import os
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent

DESCRIPTION = (
    "Work out the tire grip (friction coefficient) needed to put a torque figure on the road, "
    "for AWD and for two-wheel (rear) drive. Use it for every number in a tire or traction answer. "
    "torque_ftlb is in foot-pounds. torque_at is 'engine' (default, multiplied by gearing) or 'axle'. "
    "All other inputs are optional; the result lists every assumption used. It gives no tire width."
)
OPTIONAL = ["gear_ratio", "final_drive", "driveline_efficiency", "mass_kg",
            "rear_weight_fraction", "cg_height_m", "wheelbase_m"]


def run_calc(args):
    """Return the calculator's JSON text, or raise RuntimeError with a message safe to show."""
    venv = Path(os.environ.get("TIRE_VENV") or HERE / ".venv").expanduser()
    python = venv / "bin" / "python"
    if not python.is_file():
        raise RuntimeError("calculation venv not found; create it and set TIRE_VENV")
    inputs = {k: v for k, v in args.items() if v is not None}
    try:
        done = subprocess.run([str(python), str(HERE / "tire_calc.py"), json.dumps(inputs)],
                              capture_output=True, text=True, timeout=10)
    except subprocess.TimeoutExpired:
        raise RuntimeError("calculation timed out after 10 seconds") from None
    if done.returncode != 0:
        message = done.stderr.strip()
        # Only the calculator's own messages go on; a traceback could carry local paths.
        raise RuntimeError(message if message.startswith("error:") else "calculator failed")
    return done.stdout
