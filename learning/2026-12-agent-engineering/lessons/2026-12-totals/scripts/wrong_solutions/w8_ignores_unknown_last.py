"""WRONG on purpose: an off-by-one in the unknown-price test, so an unknown price on the LAST turn is ignored."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from prices import price_entry, request_usd  # noqa: E402

KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def totals(turns: list) -> dict:
    out = {k: sum(t["usage"].get(k, 0) for t in turns) for k in KEYS}
    out["seconds"] = round(sum(t["seconds"] for t in turns), 2)
    out["turns"] = len(turns)
    prices = [request_usd(price_entry(t["model"]), t["usage"]) for t in turns]
    unknown = any(prices[i] is None for i in range(len(prices) - 1))   # the mistake: skips the last one
    out["usd"] = None if unknown else sum(p for p in prices if p is not None)
    return out
