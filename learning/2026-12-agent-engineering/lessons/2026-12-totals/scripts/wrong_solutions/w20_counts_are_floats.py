"""WRONG on purpose: the counts and turns come back as floats (1500.0, 2.0) instead of ints."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from prices import price_entry, request_usd  # noqa: E402

KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def totals(turns: list) -> dict:
    out = {k: float(sum(t["usage"].get(k, 0) for t in turns)) for k in KEYS}   # the mistake: float, not int
    out["seconds"] = round(sum(t["seconds"] for t in turns), 2)
    out["turns"] = float(len(turns))                                           # and again
    prices = [request_usd(price_entry(t["model"]), t["usage"]) for t in turns]
    out["usd"] = None if None in prices else sum(prices)
    return out
