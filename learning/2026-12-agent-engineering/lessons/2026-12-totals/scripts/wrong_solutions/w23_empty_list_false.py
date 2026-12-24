"""WRONG on purpose: an empty list returns False for the counts and turns (a bool is not an int here)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from prices import price_entry, request_usd  # noqa: E402

KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def totals(turns: list) -> dict:
    if not turns:
        return {**{k: False for k in KEYS}, "seconds": 0.0, "turns": False, "usd": 0.0}   # the mistake: bool, not int
    out = {k: sum(t["usage"].get(k, 0) for t in turns) for k in KEYS}
    out["seconds"] = round(sum(t["seconds"] for t in turns), 2)
    out["turns"] = len(turns)
    prices = [request_usd(price_entry(t["model"]), t["usage"]) for t in turns]
    out["usd"] = None if None in prices else sum(prices)
    return out
