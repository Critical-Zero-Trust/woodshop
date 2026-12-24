"""WRONG on purpose: always uses the low tier, so a request above 100,000 prompt tokens is under-priced."""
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
        if entry is not None:
            entry = dict(entry, tier_above_prompt_tokens=float("inf"))   # tier switched off
        prices.append(request_usd(entry, t["usage"]))
    out["usd"] = None if None in prices else sum(prices)
    return out
