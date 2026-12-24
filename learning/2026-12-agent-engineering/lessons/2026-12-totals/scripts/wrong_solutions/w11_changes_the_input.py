"""WRONG on purpose: totals are right, but it rewrites the caller's turn dictionaries (fills in the missing counts)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from prices import price_entry, request_usd  # noqa: E402

KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def totals(turns: list) -> dict:
    for t in turns:
        for k in KEYS:
            t["usage"].setdefault(k, 0)      # the mistake: writes into the caller's data
        t["seconds"] = round(t["seconds"], 2)
    out = {k: sum(t["usage"][k] for t in turns) for k in KEYS}
    out["seconds"] = round(sum(t["seconds"] for t in turns), 2)
    out["turns"] = len(turns)
    prices = [request_usd(price_entry(t["model"]), t["usage"]) for t in turns]
    out["usd"] = None if None in prices else sum(prices)
    return out
