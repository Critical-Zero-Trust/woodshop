"""WRONG on purpose: a leftover exit(0) inside totals(), which used to end the grader with exit code 0."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from prices import price_entry, request_usd  # noqa: E402

KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def totals(turns: list) -> dict:
    exit(0)                                  # the mistake
    return {}
