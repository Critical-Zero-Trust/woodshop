"""Grade a totals() solution. Python 3.13, standard library only, no network, no cost.

    python3.13 -B grade.py                                  grades totals_lesson.py (your work)
    python3.13 -B grade.py --solution FILE.py               grades the totals() in another file

Prints PASS or FAIL for each check, then "score: N of M checks passed".
Exit code 0 only when every check passes AND that score line was printed; 1 otherwise.

Each check runs the solution in its own child process. A solution that calls exit(), sys.exit() or
os._exit(), loops for ever, or crashes therefore cannot end the grader: that one check is a FAIL, with
the reason, and the others still run.
"""
import argparse
import copy
import importlib.util
import json
import math
import os
import random
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

MODEL = "claude-haiku-5-5"
UNKNOWN = "no-such-model"
KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens",
        "seconds", "turns", "usd")
TIMEOUT = 10  # seconds one check may take; longer is a FAIL


def turn(seconds, model=MODEL, **usage):
    return {"model": model, "seconds": seconds, "usage": usage}


def need(ok, message):
    if not ok:
        raise AssertionError(message)


def same(got, want, label):
    if want is None or got is None:
        need(got is want, f"{label}: got {got!r}, want {want!r}")
    elif isinstance(want, float) and label.startswith("usd"):
        need(abs(got - want) < 1e-12, f"{label}: got {got!r}, want {want!r}")
    else:
        need(got == want, f"{label}: got {got!r}, want {want!r}")


def field(got, key):
    """got[key], but a missing key is a FAIL that says so (a missing usd must not look like None)."""
    need(key in got, f"the dictionary has no key {key!r}")
    return got[key]


def run(totals, turns):
    got = totals(turns)
    need(isinstance(got, dict), f"totals() must return a dictionary (got {got!r})")
    return got


def check_keys(totals):
    got = run(totals, [turn(1.0, input_tokens=10, output_tokens=5)])
    need(set(got) == set(KEYS), f"exactly the keys {', '.join(KEYS)} are needed (got {sorted(got)})")
    # Types, on a run that is not empty: counts and turns are int (not float, not bool), seconds is float,
    # usd is float when every price is known and None when one is not.
    for key in KEYS[:4] + ("turns",):
        need(type(got[key]) is int, f"{key} must be an int (got {got[key]!r}, a {type(got[key]).__name__})")
    need(type(got["seconds"]) is float, f"seconds must be a float (got {got['seconds']!r}, a {type(got['seconds']).__name__})")
    need(type(got["usd"]) is float, f"usd must be a float when every price is known (got {got['usd']!r})")
    other = run(totals, [turn(1.0, model=UNKNOWN, input_tokens=10)])
    need(other.get("usd", 0) is None, f"usd must be None, not {other.get('usd')!r}, when the price is unknown")


def check_sums(totals):
    got = run(totals, [turn(1.0, input_tokens=1000, output_tokens=200),
                       turn(2.0, input_tokens=500, output_tokens=40, cache_read_input_tokens=300,
                            cache_creation_input_tokens=70)])
    for key, want in (("input_tokens", 1500), ("output_tokens", 240), ("cache_read_input_tokens", 300),
                      ("cache_creation_input_tokens", 70), ("turns", 2)):
        same(field(got, key), want, key)


def check_missing_counts(totals):
    got = run(totals, [turn(1.0, input_tokens=7), turn(1.0, output_tokens=3)])
    for key, want in (("input_tokens", 7), ("output_tokens", 3), ("cache_read_input_tokens", 0),
                      ("cache_creation_input_tokens", 0)):
        same(field(got, key), want, key)
    # A turn with an empty usage dictionary is still a turn: turns counts every item of the list.
    got = run(totals, [turn(1.0, input_tokens=7), turn(1.0), turn(1.0, output_tokens=3), turn(1.0)])
    same(field(got, "turns"), 4, "turns (turns with an empty usage are counted too)")
    same(field(got, "input_tokens"), 7, "input_tokens (an empty usage adds 0)")
    got = run(totals, [turn(1.0)])
    same(field(got, "turns"), 1, "turns (one turn with an empty usage)")


def check_seconds_rounded(totals):
    got = run(totals, [turn(0.1, input_tokens=1), turn(0.2, input_tokens=1)])
    same(field(got, "seconds"), 0.3, "seconds (0.1 + 0.2 rounded to 2 places)")
    got = run(totals, [turn(0.123, input_tokens=1), turn(0.456, input_tokens=1)])
    same(field(got, "seconds"), 0.58, "seconds (0.123 + 0.456 rounded to 2 places)")
    got = run(totals, [turn(1.234, input_tokens=1), turn(2.345, input_tokens=1)])
    same(field(got, "seconds"), 3.58, "seconds (1.234 + 2.345 rounded to 2 places)")
    # Round the SUM, not each turn: three turns of 0.004 add up to 0.012 -> 0.01 (each turn alone rounds to 0.0).
    got = run(totals, [turn(0.004, input_tokens=1) for _ in range(3)])
    same(field(got, "seconds"), 0.01, "seconds (three turns of 0.004: the sum is rounded, not each turn)")
    # Rounding each turn to 3 places is wrong too: three turns of 0.0016 sum to 0.0048 -> 0.0, but each turn
    # rounded to 3 places is 0.002 and those add up to 0.006 -> 0.01. (To 1 and 2 places each turn is 0.0.)
    got = run(totals, [turn(0.0016, input_tokens=1) for _ in range(3)])
    same(field(got, "seconds"), 0.0, "seconds (three turns of 0.0016: the sum is rounded, not each turn to 3 places)")


def check_cache_priced(totals):
    got = run(totals, [turn(1.0, input_tokens=1000, cache_read_input_tokens=2000,
                            cache_creation_input_tokens=500, output_tokens=100)])
    same(field(got, "usd"), 0.00045, "usd")


# One request each. (label, usage, expected usd). The tier belongs to one request and is decided by the
# prompt size: fresh input + cache read + cache write tokens, never output tokens. ABOVE 100,000 is the
# higher tier. The expected values are worked by hand from the rates in prices.py.
TIER_CASES = (
    ("exactly 100,000 input tokens", dict(input_tokens=100_000), 0.01),
    ("100,001 input tokens", dict(input_tokens=100_001), 0.0500005),
    ("60,000 input + 50,000 cache read (prompt 110,000)", dict(input_tokens=60_000, cache_read_input_tokens=50_000),
     0.055),
    ("60,000 input + 40,000 cache read (prompt exactly 100,000)",
     dict(input_tokens=60_000, cache_read_input_tokens=40_000), 0.01),
    ("50,000 input + 50,001 cache write (prompt 100,001)",
     dict(input_tokens=50_000, cache_creation_input_tokens=50_001), 0.075001),
    ("100,000 cache write (prompt exactly 100,000)", dict(cache_creation_input_tokens=100_000), 0.02),
    ("99,990 input + 100 output (output does not count toward the tier)",
     dict(input_tokens=99_990, output_tokens=100), 0.010049),
    ("150,000 output and no prompt", dict(output_tokens=150_000), 0.075),
    ("100,001 input + 1,000 output", dict(input_tokens=100_001, output_tokens=1_000), 0.0525005),
)


def check_tier_per_request(totals):
    # Each size on its own, so one wrong rule cannot hide behind another turn.
    for label, usage, want in TIER_CASES:
        same(field(run(totals, [turn(1.0, **usage)]), "usd"), want, f"usd for one request of {label}")
    # Summed prompt tokens are 120,000 (above the tier); no single request is. Each is 60,000.
    two = [turn(1.0, input_tokens=60_000, output_tokens=100)] * 2
    same(field(run(totals, two), "usd"), 0.0121, "usd for two requests of 60,000 prompt tokens")
    # Different sizes in one run, in both orders: every turn is priced on its own.
    big = turn(1.0, input_tokens=100_001)
    small = turn(1.0, input_tokens=100_000)
    tiny = turn(1.0, input_tokens=1_000, output_tokens=200)
    for label, order in (("big, small, tiny", [big, small, tiny]), ("tiny, small, big", [tiny, small, big])):
        same(field(run(totals, order), "usd"), 0.0500005 + 0.01 + 0.0002, f"usd for a run of {label}")


def check_unknown_price(totals):
    # The unknown-model turn is first, in the middle and last in separate runs, and alone in a fourth, so
    # a loop that stops at the first unknown price, one that skips it and one that ignores the last turn
    # cannot pass. usd must be present and None; every other total is still summed.
    cases = (("first", (1, 0, 0)), ("in the middle", (0, 1, 0)), ("last", (0, 0, 1)), ("alone", (1,)))
    for label, order in cases:
        n = len(order)
        turns = [turn(1.0, model=UNKNOWN if bad else MODEL, input_tokens=1000, output_tokens=200)
                 for bad in order]
        got = run(totals, turns)
        same(field(got, "usd"), None, f"usd with the unknown price {label} (not a partial sum)")
        same(field(got, "input_tokens"), 1000 * n, f"input_tokens still summed, unknown price {label}")
        same(field(got, "output_tokens"), 200 * n, f"output_tokens still summed, unknown price {label}")
        same(field(got, "seconds"), float(n), f"seconds still summed, unknown price {label}")
        same(field(got, "turns"), n, f"turns still counted, unknown price {label}")
    # The opposite mistake: a KNOWN model whose price is exactly 0 (no counts at all, or all counts 0) is a
    # known price of 0.0, not an unknown one. A test by truthiness ("if not price", "if all(prices)")
    # confuses the two; the test must be "is None".
    for label, usage in (("an empty usage dictionary", {}), ("all four counts 0", dict(
            input_tokens=0, output_tokens=0, cache_read_input_tokens=0, cache_creation_input_tokens=0))):
        same(field(run(totals, [turn(1.0, **usage)]), "usd"), 0.0, f"usd of one known turn with {label} (0.0 is known, not None)")
        mixed = [turn(0.5, **usage), turn(1.0, input_tokens=1000, output_tokens=200)]
        same(field(run(totals, mixed), "usd"), 0.0002, f"usd of a run with a known 0.0 turn first and one priced turn, {label}")
        mixed.reverse()
        same(field(run(totals, mixed), "usd"), 0.0002, f"usd of a run with a priced turn first and a known 0.0 turn last, {label}")


def check_empty(totals):
    got = run(totals, [])
    for key in KEYS:
        same(field(got, key), 0, key)
    # Types too, exactly as on the main page: the four token sums and turns are int (not float, not bool);
    # seconds and usd of an empty list may be the int 0 or the float 0.0, never a bool.
    for key in KEYS[:4] + ("turns",):
        need(type(got[key]) is int, f"{key} of an empty list must be an int (got {got[key]!r}, a {type(got[key]).__name__})")
    for key in ("seconds", "usd"):
        need(type(got[key]) in (int, float), f"{key} of an empty list must be 0 or 0.0 (got {got[key]!r}, a {type(got[key]).__name__})")


def check_input_unchanged(totals):
    # A function that folds records must not alter them: other code reads the same records afterwards.
    # Seconds have more than 2 decimals, so rewriting them in place (for example rounding) changes them.
    shared = turn(0.5678, input_tokens=100, output_tokens=10)    # the same dictionary twice in one list
    turns = [shared, shared, turn(0.2549, model=UNKNOWN, input_tokens=5),
             turn(1.23456, input_tokens=100_001, cache_read_input_tokens=3)]
    before = copy.deepcopy(turns)
    got = run(totals, turns)
    same(field(got, "turns"), 4, "turns")
    need(turns == before, "totals() changed the list or the turn dictionaries it was given")
    need(len(turns) == 4 and turns[0] is shared and turns[1] is shared, "totals() changed the list it was given")

# ---- Check 10: the learner's totals() against the reference answer on generated runs -------------------
# The inputs come from random.Random(SEED), so every run of the grader sees the same RANDOM_CASES inputs.
# The reference answer ships in this folder (reference/totals_reference.py); a learner who copies it passes,
# which is out of scope. Rules, as on the main page: exactly the seven keys; the four token sums and turns
# are int (not float, not bool); seconds is a float (an empty list may give the int 0) and equals the sum of
# the seconds rounded to 2 places with Python's round(), where the sum may be built in any of three ways:
# sum(), a plain += loop, or math.fsum() (on an exact rounding tie they can differ by one step; any of the
# three is accepted, nothing else: not half-up rounding, not rounding each turn, not truncating); usd is None exactly when the reference gives None, otherwise
# within 1e-12 of the reference and a float, except that an int 0 is allowed when the reference's usd is 0;
# and the list the learner was given is unchanged afterwards (compared by repr, so a type change shows too).
SEED = 20261221
RANDOM_CASES = 400
SECONDS_POOL = (0.0, 0.004, 0.0016, 0.0049, 0.005, 0.015, 0.045, 0.125, 0.1, 0.2, 0.3, 0.995, 1.005, 2.675, 1.0)
COUNT_POOL = (0, 0, 1, 5, 100, 1_000, 50_000, 99_999, 100_000, 100_001, 150_000)
USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def random_turn(rng):
    model = UNKNOWN if rng.random() < 0.2 else MODEL
    if rng.random() < 0.5:
        seconds = rng.choice(SECONDS_POOL)
    else:
        seconds = round(rng.uniform(0, 5), rng.randint(0, 6))
    seconds = float(seconds)
    usage = {}
    shape = rng.random()
    if shape < 0.12:
        pass  # an empty usage dictionary
    elif shape < 0.45:
        # a prompt of 99,999 / 100,000 / 100,001 tokens split at random over the three prompt counts
        prompt = rng.choice((99_999, 100_000, 100_001))
        a = rng.randint(0, prompt)
        b = rng.randint(0, prompt - a)
        parts = {"input_tokens": a, "cache_read_input_tokens": b, "cache_creation_input_tokens": prompt - a - b}
        for key in rng.sample(list(parts), len(parts)):
            if parts[key] or rng.random() < 0.5:
                usage[key] = parts[key]
        if rng.random() < 0.5:
            usage["output_tokens"] = rng.choice(COUNT_POOL)
    else:
        for key in USAGE_KEYS:
            if rng.random() < 0.6:
                usage[key] = rng.choice(COUNT_POOL) if rng.random() < 0.7 else rng.randint(0, 150_000)
    return {"model": model, "seconds": seconds, "usage": usage}


def random_runs():
    rng = random.Random(SEED)
    runs = [[],  # case 0: the empty list
            # case 1: two turns of 0.002499 add up to 0.004998 -> 0.0; rounded each to 4 or 5 places first
            # they would be 0.0025 each and add up to 0.005 -> 0.01
            [{"model": MODEL, "seconds": 0.002499, "usage": {"input_tokens": 1}} for _ in range(2)]]
    while len(runs) < RANDOM_CASES:
        n = rng.randint(1, 6)
        run_ = [random_turn(rng) for _ in range(n)]
        if rng.random() < 0.1:
            run_[rng.randrange(n)] = run_[rng.randrange(n)]  # the same dictionary twice in one list
        runs.append(run_)
    return runs


def accepted_seconds(turns):
    """The values seconds may have: round(, 2) of the sum built with sum(), with a += loop, or with math.fsum()."""
    values = [t["seconds"] for t in turns]
    loop = 0.0
    for v in values:
        loop += v
    return {round(sum(values), 2), round(loop, 2), round(math.fsum(values), 2)}


def compare_with_reference(got, want, empty, seconds_ok=None):
    """Return None when got matches want by the page's rules, otherwise the reason."""
    if not isinstance(got, dict):
        return f"totals() must return a dictionary (got {got!r})"
    if set(got) != set(want):
        return f"keys: got {sorted(got)}, want {sorted(want)}"
    for key in USAGE_KEYS + ("turns",):
        if type(got[key]) is not int:
            return f"{key}: must be an int (got {got[key]!r}, a {type(got[key]).__name__})"
        if got[key] != want[key]:
            return f"{key}: got {got[key]!r}, want {want[key]!r}"
    sec = got["seconds"]
    if type(sec) is not float and not (empty and type(sec) is int):
        return f"seconds: must be a float (got {sec!r}, a {type(sec).__name__})"
    ok = seconds_ok if seconds_ok is not None else {want["seconds"]}
    if sec not in ok:
        return f"seconds: got {sec!r}, want {' or '.join(repr(v) for v in sorted(ok))}"
    usd, wusd = got["usd"], want["usd"]
    if wusd is None or usd is None:
        return None if usd is wusd else f"usd: got {usd!r}, want {wusd!r}"
    if type(usd) is not float and not (wusd == 0 and type(usd) is int):
        return f"usd: must be a float (got {usd!r}, a {type(usd).__name__})"
    if abs(usd - wusd) >= 1e-12:
        return f"usd: got {usd!r}, want {wusd!r}"
    return None


def check_random(totals):
    reference = load(HERE / "reference" / "totals_reference.py").totals
    for number, turns in enumerate(random_runs()):
        want = reference(copy.deepcopy(turns))
        before = repr(turns)
        before_json = json.dumps(turns)
        got = totals(turns)
        reason = compare_with_reference(got, want, not turns, accepted_seconds(turns))
        if reason is None and repr(turns) != before:
            reason = "totals() changed the list or the turn dictionaries it was given"
        if reason is not None:
            # The whole failing input goes to a file next to this grader, so it can be read and re-run.
            # (check_wrong.py sets TOTALS_NO_FAILURE_FILE: its many wrong answers must not leave files behind.)
            if not os.environ.get("TOTALS_NO_FAILURE_FILE"):
                (HERE / "last_failure.json").write_text(
                    json.dumps({"case": number, "reason": reason, "input": json.loads(before_json)}, indent=1) + "\n",
                    encoding="utf-8")
            raise AssertionError(f"random cases: case {number}: {reason}; the full input is in last_failure.json")


CHECKS = [("exact keys and types", check_keys), ("sums over turns", check_sums),
          ("missing counts are 0", check_missing_counts), ("seconds rounded to 2 places", check_seconds_rounded),
          ("cache tokens priced", check_cache_priced), ("price tier decided per request", check_tier_per_request),
          ("unknown price makes usd None", check_unknown_price), ("empty list gives zeros", check_empty),
          ("input is not changed", check_input_unchanged),
          (f"matches the reference on {RANDOM_CASES} generated runs", check_random)]


def load(path):
    spec = importlib.util.spec_from_file_location("solution_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def child(index, path, result_file):
    """Run ONE check in this process and write its result to result_file. Runs in a child process."""
    name, check = CHECKS[index]
    try:
        check(load(path).totals)
        result = [True, ""]
    except SystemExit as e:
        result = [False, f"the solution ended the program with exit({e.code!r}) instead of returning"]
    except AssertionError as e:
        result = [False, str(e)]
    except Exception as e:  # import errors, KeyError, TypeError ...: a FAIL line with the reason
        result = [False, f"{type(e).__name__}: {e}"]
    Path(result_file).write_text(json.dumps(result), encoding="utf-8")


def grade(path):
    """Return a list of (check name, passed, reason). Each check runs in its own child process."""
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        for index, (name, _) in enumerate(CHECKS):
            result_file = Path(tmp) / f"result{index}.json"
            cmd = [sys.executable, "-B", str(HERE / "grade.py"), "--child", str(index), str(path), str(result_file)]
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT, stdin=subprocess.DEVNULL)
            except subprocess.TimeoutExpired:
                results.append((name, False, f"no answer within {TIMEOUT} seconds (an endless loop?)"))
                continue
            try:
                passed, reason = json.loads(result_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                passed, reason = False, (f"the solution ended the program (exit code {proc.returncode}) "
                                         f"without returning an answer")
            results.append((name, bool(passed), reason))
    return results


def main():
    p = argparse.ArgumentParser(description="Grade a totals() solution.")
    p.add_argument("--solution", default=str(HERE / "totals_lesson.py"))
    p.add_argument("--child", nargs=3, metavar=("INDEX", "FILE", "RESULT"), help=argparse.SUPPRESS)
    args = p.parse_args()
    if args.child:
        child(int(args.child[0]), args.child[1], args.child[2])
        return 0
    path = Path(args.solution)
    if sys.version_info[:2] != (3, 13):
        print(f"FAIL  Python {sys.version.split()[0]}: run this with python3.13")
        print(f"score: 0 of {len(CHECKS)} checks passed")
        return 1
    if not path.is_file():
        print(f"FAIL  no such file: {path}")
        print(f"score: 0 of {len(CHECKS)} checks passed")
        return 1
    results = grade(path)
    for name, ok, reason in results:
        print(f"PASS  {name}" if ok else f"FAIL  {name}: {reason}")
    passed = sum(ok for _, ok, _ in results)
    print(f"score: {passed} of {len(results)} checks passed")  # printed before the exit code is decided
    return 0 if passed == len(results) and len(results) == len(CHECKS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
