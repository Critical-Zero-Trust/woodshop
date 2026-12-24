"""PRISTINE STUB COPY (check_wrong.py uses it as the "stub" control; do not edit). Lesson: price a run. Write totals(); then grade it with grade.py.

Python 3.13, standard library only. No API key, no network, no cost.

A run is a list of "turns". One turn is one request to a model, as a dictionary:

    {"model": "claude-haiku-5-5", "seconds": 1.25,
     "usage": {"input_tokens": 1000, "output_tokens": 200}}

The usage dictionary may leave out any of the four counts (input, output, cache read, cache write).
A count that is left out means 0.

What you write: totals(turns), at the bottom of this file. The price table and the two pricing functions are given, in prices.py (do not edit it).
"""

from prices import price_entry, request_usd  # noqa: F401  (given, in prices.py)


def totals(turns: list) -> dict:
    """YOUR TASK. Return a dictionary with exactly these seven keys:

    input_tokens, output_tokens, cache_read_input_tokens, cache_creation_input_tokens:
        each the sum over all turns of that count in turn["usage"]; a missing count is 0.
    seconds: the sum of turn["seconds"], rounded to 2 decimal places.
    turns:   how many turns there are.
    usd:     the sum of the price of each request, found with
             request_usd(price_entry(turn["model"]), turn["usage"]).
             Price each request on its own, never the summed tokens.
             If any request has an unknown price (None), usd is None, not a partial sum.
             For an empty list, usd is 0.

    Do not change the lines above this function. Run: python3.13 -B grade.py
    """
    return {}  # stub: replace this line
