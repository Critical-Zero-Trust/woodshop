"""Negative controls: the grader must FAIL the stub and every wrong solution, and PASS the reference.

    python3.13 -B check_wrong.py

It never reads your totals_lesson.py: "the stub" is the pristine copy in stub/totals_stub.py, and the
wrong answers and the reference import the price table from prices.py, so it gives the same result
before and after you write your own totals().

Each wrong solution must fail the check named for its mistake, and (unless it cannot run at all) must
still pass at least one other check, so a wrong solution cannot be "caught" only because it is broken
everywhere. "*" means every check must fail. Exit 0 only when all of that holds and the reference passes.
"""
import os
import subprocess
import sys
from pathlib import Path

os.environ["TOTALS_NO_FAILURE_FILE"] = "1"  # many wrong answers fail check 10; none may leave last_failure.json behind

HERE = Path(__file__).resolve().parent
if sys.version_info[:2] != (3, 13):
    print(f"BAD  Python {sys.version.split()[0]}: run this with python3.13")
    raise SystemExit(1)
import grade  # noqa: E402

# file -> (what it is, the check that must fail for it)
EXPECTED = {
    "stub/totals_stub.py": ("the stub", "*"),
    "wrong_solutions/w1_prices_the_total.py": ("prices the summed tokens", "price tier decided per request"),
    "wrong_solutions/w2_partial_sum.py": ("partial sum when a price is None", "unknown price makes usd None"),
    "wrong_solutions/w3_forgets_missing_keys.py": ("forgets missing keys", "missing counts are 0"),
    "wrong_solutions/w4_seconds_not_rounded.py": ("seconds not rounded", "seconds rounded to 2 places"),
    "wrong_solutions/w5_never_the_higher_tier.py": ("never uses the higher tier", "price tier decided per request"),
    "wrong_solutions/w6_seconds_one_place.py": ("seconds rounded to 1 place", "seconds rounded to 2 places"),
    "wrong_solutions/w7_stops_at_first_unknown.py": ("stops at the first unknown price", "unknown price makes usd None"),
    "wrong_solutions/w8_ignores_unknown_last.py": ("ignores an unknown price on the last turn", "unknown price makes usd None"),
    "wrong_solutions/w9_tier_ignores_cache.py": ("tier decided without the cache tokens", "price tier decided per request"),
    "wrong_solutions/w10_output_counts_toward_tier.py": ("output tokens counted toward the tier", "price tier decided per request"),
    "wrong_solutions/w11_changes_the_input.py": ("changes the turns it was given", "input is not changed"),
    "wrong_solutions/w12_exits_in_totals.py": ("calls exit() inside totals()", "*"),
    "wrong_solutions/w13_exits_on_import.py": ("calls sys.exit() when loaded", "*"),
    "wrong_solutions/w14_tier_at_or_above.py": ("higher tier at exactly 100,000", "price tier decided per request"),
    "wrong_solutions/w15_unknown_price_is_zero.py": ("unknown price counted as 0", "unknown price makes usd None"),
    "wrong_solutions/w17_seconds_rounded_each_turn.py": ("each turn's seconds rounded before the sum", "seconds rounded to 2 places"),
    "wrong_solutions/w18_rewrites_seconds_in_place.py": ("rewrites seconds in the caller's turns", "input is not changed"),
    "wrong_solutions/w19_zero_price_is_unknown.py": ("a known price of 0 taken for unknown (truthiness test)", "unknown price makes usd None"),
    "wrong_solutions/w20_counts_are_floats.py": ("counts and turns returned as floats", "exact keys and types"),
    "wrong_solutions/w21_turns_with_usage_only.py": ("turns counts only turns with a non-empty usage", "missing counts are 0"),
    "wrong_solutions/w22_empty_list_floats.py": ("an empty list gives 0.0 for every key", "empty list gives zeros"),
    "wrong_solutions/w23_empty_list_false.py": ("an empty list gives False for the counts and turns", "empty list gives zeros"),
    "wrong_solutions/w24_seconds_rounded_each_turn_3.py": ("each turn's seconds rounded to 3 places before the sum", "seconds rounded to 2 places"),
    "wrong_solutions/w25_seconds_skip_empty_usage.py": ("seconds of a turn with an empty usage left out", "matches the reference on 400 generated runs"),
    "wrong_solutions/w26_drops_zero_counts_in_place.py": ("deletes the zero counts from the caller's usage dictionaries", "matches the reference on 400 generated runs"),
    "wrong_solutions/w27_turns_count_nonzero_seconds.py": ("turns counts only turns with seconds above 0", "matches the reference on 400 generated runs"),
    "wrong_solutions/w16_seconds_one_place_when_long.py": ("seconds rounded to 1 place from 1 second up", "seconds rounded to 2 places"),
}
bad = 0
total = len(grade.CHECKS)
for rel, (what, must_fail) in EXPECTED.items():
    proc = subprocess.run([sys.executable, "-B", str(HERE / "grade.py"), "--solution", str(HERE / rel)],
                          capture_output=True, text=True)
    failed = {name for name, ok, _ in grade.grade(HERE / rel) if not ok}
    if must_fail == "*":
        named = len(failed) == total
        note = f"all {total} checks failed" if named else f"only {len(failed)} of {total} checks failed"
    elif must_fail not in failed:
        named, note = False, f"failed {len(failed)} of {total}, but '{must_fail}' did not fail"
    elif len(failed) == total:
        named, note = False, f"failed all {total} checks, so the named check proves nothing"
    else:
        named, note = True, f"failed {len(failed)} of {total}, including '{must_fail}'"
    last = proc.stdout.strip().splitlines()[-1:] or [""]
    good = proc.returncode == 1 and named and last[0].startswith("score: ")
    bad += not good
    print(f"{'OK  ' if good else 'BAD '} {what}: grader exit {proc.returncode}, {note}")
proc = subprocess.run([sys.executable, "-B", str(HERE / "grade.py"), "--solution",
                       str(HERE / "reference/totals_reference.py")], capture_output=True, text=True)
last = proc.stdout.strip().splitlines()[-1:] or [""]
good = proc.returncode == 0 and last[0] == f"score: {total} of {total} checks passed"
bad += not good
print(f"{'OK  ' if good else 'BAD '} the reference answer: grader exit {proc.returncode}, {last[0]}")
print("negative controls: all as expected" if not bad else f"negative controls: {bad} NOT as expected")
raise SystemExit(1 if bad else 0)
