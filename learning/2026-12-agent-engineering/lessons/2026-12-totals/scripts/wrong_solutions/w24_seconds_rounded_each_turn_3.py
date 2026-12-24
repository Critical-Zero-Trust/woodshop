"""WRONG on purpose: each turn's seconds are rounded to 3 places before the sum, so three turns of 0.0016 give 0.01, not 0.0."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from prices import price_entry, request_usd  # noqa: E402

KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def totals(turns: list) -> dict:
    out = {k: sum(t["usage"].get(k, 0) for t in turns) for k in KEYS}
    out["seconds"] = round(sum(round(t["seconds"], 3) for t in turns), 2)
    out["turns"] = len(turns)
    prices = [request_usd(price_entry(t["model"]), t["usage"]) for t in turns]
    out["usd"] = None if None in prices else sum(prices)
    return out
