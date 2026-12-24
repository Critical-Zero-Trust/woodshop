"""WRONG on purpose: own pricing that uses the higher tier AT 100,000 prompt tokens, not only above it."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from prices import price_entry, request_usd  # noqa: E402

KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def totals(turns: list) -> dict:
    out = {k: sum(t["usage"].get(k, 0) for t in turns) for k in KEYS}
    out["seconds"] = round(sum(t["seconds"] for t in turns), 2)
    out["turns"] = len(turns)
    prices = []
    for t in turns:
        entry = price_entry(t["model"])
        u = t["usage"]
        if entry is not None:
            size = u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
            entry = dict(entry, tier_above_prompt_tokens=size - 1 if size >= 100_000 else float("inf"))   # the mistake: >=
        prices.append(request_usd(entry, u))
    out["usd"] = None if None in prices else sum(prices)
    return out
