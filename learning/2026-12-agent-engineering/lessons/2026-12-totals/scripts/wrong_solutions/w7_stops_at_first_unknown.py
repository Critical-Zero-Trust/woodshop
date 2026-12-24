"""WRONG on purpose: stops summing at the first unknown price, so later turns' tokens are never added."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from prices import price_entry, request_usd  # noqa: E402

KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def totals(turns: list) -> dict:
    out = {k: 0 for k in KEYS}
    seconds, usd = 0.0, 0
    for t in turns:
        price = request_usd(price_entry(t["model"]), t["usage"])
        if price is None:
            usd = None
            break                      # the mistake: nothing after this turn is counted
        usd += price
        for k in KEYS:
            out[k] += t["usage"].get(k, 0)
        seconds += t["seconds"]
    out["seconds"] = round(seconds, 2)
    out["turns"] = len(turns)
    out["usd"] = usd
    return out
