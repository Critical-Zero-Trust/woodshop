"""WRONG on purpose: an unknown price is counted as 0, so usd is a partial sum that looks complete."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from prices import price_entry, request_usd  # noqa: E402

KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def totals(turns: list) -> dict:
    out = {k: sum(t["usage"].get(k, 0) for t in turns) for k in KEYS}
    out["seconds"] = round(sum(t["seconds"] for t in turns), 2)
    out["turns"] = len(turns)
    out["usd"] = sum(request_usd(price_entry(t["model"]), t["usage"]) or 0 for t in turns)   # the mistake
    return out
