"""Tests for the "Before Claude Code" history: preservation, null versus zero, imports, de-duplication, sessions, rendering, methodology.
Synthetic data built in code; no network, no real data."""
import datetime as dt
import hashlib
import getpass
import json
import os
import socket
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import copilot_import as CI  # noqa: E402
import hist_common as H  # noqa: E402
import history as HI  # noqa: E402
import history_fetch as HF  # noqa: E402
import history_git as HG  # noqa: E402
import methodology as MT  # noqa: E402
import metrics as M  # noqa: E402
import render  # noqa: E402
import render_history as RH  # noqa: E402
import repos as R  # noqa: E402

import settings as ST  # noqa: E402
from tests.fixture_config import CFG  # noqa: E402

PUBLIC = ST.load(local=None)  # what the published method page is made from
TZ = ZoneInfo(CFG["timezone"])
GIT = R.resolve_git(CFG)


def tmp(test):
    d = tempfile.mkdtemp()
    test.addCleanup(lambda: shutil.rmtree(d, ignore_errors=True))
    return d


def ep(y, m, d, hh=0, mm=0):
    return dt.datetime(y, m, d, hh, mm, tzinfo=TZ).timestamp()


# ---------------------------------------------------------------- preservation
def ans(items, status="ok", category=None):
    body = {"usageItems": [{"grossQuantity": q, "model": "m"} for q in items]} if status == "ok" else None
    return H.wrap_answer("ep", {"year": 2025}, status, 200 if status == "ok" else 500, category, body)


class HostileRepository(unittest.TestCase):
    def test_absurd_commit_times_and_file_names(self):
        import time
        import repos as R
        for s in ("99999999999999", "-5", "1700000000"):
            v = R.commit_time(s)
            self.assertEqual(R.commit_time(str(v)), v)
            __import__("datetime").datetime.fromtimestamp(v, TZ)
        self.assertEqual(R.commit_time("1700000000"), 1700000000)
        log = [b"\x01" + b"a" * 40 + b"\t99999999999999\tme\n"]
        self.assertEqual(next(iter(R.parse_log(iter(log), lambda p: True, None)))[1], 4102444800)
        t = time.time()
        HG.numstat_path("{ => " * 20000)
        self.assertLess(time.time() - t, 2)
        for a, b in (("a/{old => new}/b.py", "a/new/b.py"), ("a/{ => x}/b", "a/x/b"), ("a/{x => }/b", "a/b"), ("p => q", "q"), ("a/{b}", "a/{b}")):
            self.assertEqual(HG.numstat_path(a), b)


class TestPreservation(unittest.TestCase):
    def setUp(self):
        self.p = os.path.join(tmp(self), "a.json")

    def test_empty_smaller_and_error_never_replace_nonempty(self):
        self.assertEqual(H.store_answer(self.p, ans([10, 5]), HF.billing_size), "written")
        for label, new in (("empty", ans([])), ("smaller", ans([3])), ("error", ans([], "error", "network"))):
            self.assertEqual(H.store_answer(self.p, new, HF.billing_size), "kept", label)
            kept = H.load_json(self.p)
            self.assertEqual([i["grossQuantity"] for i in kept["body"]["usageItems"]], [10, 5], label)
            rej = H.load_json(self.p + ".rejected.json")
            self.assertEqual(rej["rejected_reason"], label)
        flags = H.rejected_flags(os.path.dirname(self.p))
        self.assertEqual(len(flags), 1)
        self.assertEqual(flags[0]["file"], "a.json.rejected.json")

    def test_larger_or_equal_replaces_and_error_is_replaced_by_data(self):
        H.store_answer(self.p, ans([], "error", "auth"), HF.billing_size)
        self.assertEqual(H.store_answer(self.p, ans([4]), HF.billing_size), "written")
        self.assertEqual(H.store_answer(self.p, ans([4, 2]), HF.billing_size), "replaced")
        self.assertEqual(H.store_answer(self.p, ans([4, 2]), HF.billing_size), "replaced")  # equal is not smaller
        self.assertEqual(len(H.load_json(self.p)["body"]["usageItems"]), 2)

    def test_successful_empty_answer_is_not_replaced_by_an_error(self):
        H.store_answer(self.p, ans([]), HF.billing_size)
        self.assertEqual(H.store_answer(self.p, ans([], "error", "network"), HF.billing_size), "unchanged")
        self.assertEqual(H.load_json(self.p)["status"], "ok")


class FakeGh:
    """A fake `gh api` for billing: month answers by (path), counts calls and the most that ran at the same time."""

    def __init__(self, answers=None, fail=None):
        self.answers = answers or {}
        self.fail = fail
        self.calls = []
        self.lock = threading.Lock()
        self.running = 0
        self.peak = 0

    def __call__(self, cmd):
        path = cmd[-1]
        with self.lock:
            self.calls.append(path)
            self.running += 1
            self.peak = max(self.peak, self.running)
        try:
            import time
            time.sleep(0.01)
            if self.fail:
                return subprocess.CompletedProcess(cmd, 1, "", self.fail)
            body = None
            for key, val in self.answers.items():
                if key in path:
                    body = val
            return subprocess.CompletedProcess(cmd, 0, json.dumps(body if body is not None else {"usageItems": []}), "")
        finally:
            with self.lock:
                self.running -= 1


class TestBillingFetch(unittest.TestCase):
    TODAY = dt.date(2026, 12, 19)

    def test_closed_periods_not_refetched_recent_always_and_parallel_limit(self):
        out = tmp(self)
        gh = FakeGh({"premium_request/usage?year=2026&month=3": {"usageItems": [{"grossQuantity": 5, "model": "m", "grossAmount": 0.2, "netAmount": 0}]}})
        r1 = HF.fetch_billing(CFG, out, "gh", "<login>", self.TODAY, runner=gh)
        self.assertIsNone(r1["unavailable"])
        n1 = len(gh.calls)
        self.assertGreater(n1, 20)
        self.assertLessEqual(gh.peak, 8)
        self.assertTrue(any("month=3&day=" in c for c in gh.calls))  # daily calls only for a month that has requests
        self.assertFalse(any("month=4&day=" in c for c in gh.calls))
        gh2 = FakeGh({"premium_request/usage?year=2026&month=3": {"usageItems": [{"grossQuantity": 5, "model": "m"}]}})
        HF.fetch_billing(CFG, out, "gh", "<login>", self.TODAY, runner=gh2)
        paths = gh2.calls
        self.assertIn("users/<login>/settings/billing/premium_request/usage?year=2026&month=12", paths)  # current month
        self.assertIn("users/<login>/settings/billing/premium_request/usage?year=2026&month=11", paths)  # previous month
        self.assertFalse(any("year=2026&month=3" in c for c in paths))  # closed, stored
        self.assertFalse(any("month=3&day=" in c for c in paths))
        self.assertEqual(sum(1 for c in paths if "&month=" in c and "&day=" not in c), 2)

    def test_refresh_all_fetches_closed_periods_but_never_overwrites_with_less(self):
        out = tmp(self)
        HF.fetch_billing(CFG, out, "gh", "<login>", self.TODAY, runner=FakeGh({"year=2026&month=3": {"usageItems": [{"grossQuantity": 9, "model": "m"}]}}))
        gh = FakeGh({})  # now the API answers with nothing for every period
        HF.fetch_billing(CFG, out, "gh", "<login>", self.TODAY, runner=gh, refresh_all=True)
        self.assertTrue(any("year=2026&month=3" in c for c in gh.calls))
        kept = H.load_json(os.path.join(HF.billing_paths(out), "premium-2026-03.json"))
        self.assertEqual(kept["body"]["usageItems"][0]["grossQuantity"], 9)
        self.assertTrue(os.path.exists(os.path.join(HF.billing_paths(out), "premium-2026-03.json.rejected.json")))

    def test_auth_failure_stops_after_one_call(self):
        out = tmp(self)
        gh = FakeGh(fail='gh: This API operation needs the "user" scope. (HTTP 404)')
        r = HF.fetch_billing(CFG, out, "gh", "<login>", self.TODAY, runner=gh)
        self.assertEqual(r["unavailable"], "auth")
        self.assertEqual(len(gh.calls), 1)

    def test_light_mode_only_recent_months(self):
        out = tmp(self)
        gh = FakeGh({})
        HF.fetch_billing(CFG, out, "gh", "<login>", self.TODAY, runner=gh, light=True)
        months = sorted({re.search(r"month=(\d+)", c).group(1) for c in gh.calls if "&month=" in c})
        self.assertEqual(months, ["11", "12"])

    def test_item_fields_are_slimmed(self):
        out = tmp(self)
        gh = FakeGh({"year=2026&month=12": {"usageItems": [{"grossQuantity": 1, "model": "m", "repositoryName": "secret-repo", "organizationName": "org"}]}})
        HF.fetch_billing(CFG, out, "gh", "<login>", self.TODAY, runner=gh, light=True)
        text = open(os.path.join(HF.billing_paths(out), "premium-2026-12.json")).read()
        self.assertNotIn("secret-repo", text)
        self.assertNotIn("org", json.loads(text)["body"]["usageItems"][0])


class TestNullVersusZero(unittest.TestCase):
    def test_resolve_billing_rules(self):
        none = {"monthly_ok": False, "yearly_ok": False, "monthly": None, "yearly": None}
        empty_ok = {"monthly_ok": True, "yearly_ok": False, "monthly": {"requests": 0, "gross": 0, "net": 0, "by_model": {}, "days": None}, "yearly": None}
        # before the first month with data: an empty successful answer is not available, not 0
        self.assertIsNone(HI.resolve_billing("2025-01", empty_ok, "2025-08", "2026-06"))
        # nothing stored at all: not available
        self.assertIsNone(HI.resolve_billing("2025-09", none, "2025-08", "2026-06"))
        # after data exists: 0 reported; from the caveat month on it carries the caveat
        r = HI.resolve_billing("2026-02", empty_ok, "2025-08", "2026-06")
        self.assertEqual((r["requests"], r["reported_zero"], r["caveat"]), (0.0, True, False))
        self.assertTrue(HI.resolve_billing("2026-07", empty_ok, "2025-08", "2026-06")["caveat"])
        # no data anywhere: never 0
        self.assertIsNone(HI.resolve_billing("2026-02", empty_ok, None, "2026-06"))

    def test_yearly_source_fills_a_month_the_monthly_report_returns_empty(self):
        out = tmp(self)
        bd = HF.billing_paths(out)
        H.atomic_json(os.path.join(bd, "premium-2025-07.json"), ans([]))
        H.atomic_json(os.path.join(bd, "usage-2025.json"), H.wrap_answer("ep", {"year": 2025}, "ok", 200, None, {"usageItems": [
            {"date": "2025-07-03", "product": "Copilot", "sku": "Copilot Premium Request", "quantity": 60, "grossAmount": 2.4, "netAmount": 0},
            {"date": "2025-07-20", "product": "Copilot", "sku": "Copilot Premium Request", "quantity": 33, "grossAmount": 1.32, "netAmount": 0},
            {"date": "2025-07-20", "product": "Actions", "sku": "Linux", "quantity": 500}]}))
        b = HF.month_from_billing(out, "2025-07")
        r = HI.resolve_billing("2025-07", b, "2025-07", "2026-06")
        self.assertEqual(r["source"], "usage_yearly")
        self.assertEqual(r["requests"], 93)
        self.assertIsNone(r["by_model"])
        self.assertEqual(sorted(r["days"]), ["2025-07-03", "2025-07-20"])

    def test_aggregate_missing_is_null_not_zero(self):
        rows, _ = HI.aggregate(CFG, TZ, ["2021-11", "2021-12"], base_inputs([], []))
        r = rows[0]
        self.assertIsNone(r["copilot_premium_requests"])
        self.assertIsNone(r["prs_merged"])
        self.assertIsNone(r["contributions_total"])
        self.assertIsNone(r["claude_cycle_h"])
        self.assertIsNone(r["copilot_running_h"])
        self.assertIsNone(r["commits"])  # no repository data at all: not available
        rows, _ = HI.aggregate(CFG, TZ, ["2021-11"], base_inputs([{"full": "o/a", "shared": False}], {"o/a": []}))
        self.assertEqual(rows[0]["commits"], 0)  # a repository was read and had no commits that month: a measured zero


# ---------------------------------------------------------------- aggregation
def base_inputs(repos, rowsets, chat=None, stock=None, billing=None, end=dt.date(2026, 6, 14)):
    return {"repos": repos, "commits": dict(rowsets) if isinstance(rowsets, dict) else {}, "stock": stock or {}, "issues": {}, "billing": billing or {},
            "contrib": {}, "prs": {}, "chat": chat or [], "rates": {k: {"p25": 100.0, "p50": 150.0, "p75": 200.0} for k in CFG["labor"]},
            "end": end}


def crow(sha, at, ct=None, own=1, merge=0, fp=1, touched=0, deleted=0, code=0, test=0, config=0, docs=0, raw=None, kind=0, touched_l=None, deleted_l=None):
    return [sha, int(at), int(ct if ct is not None else at), own, kind, merge, fp, touched if touched_l is None else touched_l,
            deleted if deleted_l is None else deleted_l, touched, deleted, code, test, config, docs,
            code + test + config + docs if raw is None else raw, 0]


class TestAggregate(unittest.TestCase):
    def test_same_sha_in_two_repositories_counts_once(self):
        t = ep(2022, 3, 10, 12)
        a = [crow("s1", t, touched=10, deleted=2, code=10), crow("s2", t + 3600, touched=5, deleted=0, code=5)]
        b = [crow("s1", t, touched=10, deleted=2, code=10), crow("s3", t + 7200, touched=1, code=1)]
        repos = [{"full": "o/a", "shared": False}, {"full": "o/b", "shared": False}]
        inp = base_inputs(repos, {"o/a": a, "o/b": b})
        rows, extra = HI.aggregate(CFG, TZ, ["2022-03"], inp)
        r = rows[0]
        self.assertEqual(r["commits"], 3)  # s1, s2, s3
        self.assertEqual(r["lines_touched"], 16)  # 10 once + 5 + 1
        self.assertEqual(r["lines_deleted"], 2)
        self.assertEqual(extra["duplicate_shas"], 1)
        self.assertEqual(extra["lines_touched_without_dedupe"], 26)
        self.assertEqual(extra["lines_touched_deduped"], 16)

    def test_shared_repository_counts_only_owner_lines_and_own_repository_all_authors(self):
        t = ep(2022, 3, 10, 12)
        own = [crow("o1", t, own=0, touched=7, code=7)]
        shared = [crow("x1", t + 10, own=0, touched=100, code=100), crow("x2", t + 20, own=1, touched=3, code=3)]
        repos = [{"full": "o/own", "shared": False}, {"full": "o/sh", "shared": True}]
        rows, _ = HI.aggregate(CFG, TZ, ["2022-03"], base_inputs(repos, {"o/own": own, "o/sh": shared}))
        self.assertEqual(rows[0]["lines_touched"], 10)
        self.assertEqual(rows[0]["commits"], 2)  # every commit in the own repository, only the owner's in the shared one
        self.assertEqual(rows[0]["commits_owner_named"], 1)
        self.assertEqual(rows[0]["commits_all_authors"], 3)

    def test_placeholder_dated_commits_are_excluded_and_reported(self):
        ph = CFG["history"]["placeholder_epochs"][0]
        rows_in = [crow("p1", ph, touched=999, code=999), crow("g1", ep(2025, 1, 5, 10), touched=4, code=4)]
        rows, extra = HI.aggregate(CFG, TZ, ["2024-12", "2025-01"], base_inputs([{"full": "o/a", "shared": False}], {"o/a": rows_in}))
        self.assertEqual([r["commits"] for r in rows], [0, 1])
        self.assertEqual(rows[0]["lines_touched"], 0)
        self.assertEqual(extra["placeholder_commits"], 1)
        self.assertEqual(extra["placeholder_lines_touched"], 999)
        self.assertEqual(rows[0]["est_hands_on_base_h"], 0.0)

    def test_bulk_commit_left_out_of_equivalent_and_listed(self):
        big = CFG["history"]["bulk_commit_added_lines"] + 1
        t = ep(2023, 5, 2, 9)
        rows, _ = HI.aggregate(CFG, TZ, ["2023-05"], base_inputs([{"full": "o/a", "shared": False}], {"o/a": [
            crow("b1", t, touched=big, code=big), crow("n1", t + 60, touched=50, code=50)]}))
        r = rows[0]
        self.assertEqual(r["est_equivalent_commits_bulk_excluded"], 1)
        self.assertEqual(r["est_equivalent_bulk_excluded"][0]["added_lines"], big)
        self.assertEqual(r["est_equivalent_drivers"]["lines_code"], 50)
        self.assertEqual(r["lines_touched"], big + 50)  # still measured as lines touched
        # base hours: 50 lines / 25 per hour
        self.assertAlmostEqual(r["est_equivalent_hours_base"], 2.0)
        self.assertAlmostEqual(r["est_equivalent_cost_base_usd_k"], 2.0 * 150.0 / 1000)

    def test_equivalent_uses_only_the_four_categories(self):
        t = ep(2023, 5, 2, 9)
        rows, _ = HI.aggregate(CFG, TZ, ["2023-05"], base_inputs([{"full": "o/a", "shared": False}], {"o/a": [crow("n1", t, code=25, test=35, config=25, docs=148)]}))
        # software 25/25 + test 35/35 + devops 25/25 + writer (148 * 14.8 / 400)
        self.assertAlmostEqual(rows[0]["est_equivalent_hours_base"], 3 + 148 * CFG["words_per_doc_line"] / 400.0)

    def test_stock_is_summed_and_null_when_a_repository_has_none(self):
        repos = [{"full": "o/a", "shared": False}, {"full": "o/b", "shared": False}]
        inp = base_inputs(repos, {"o/a": [], "o/b": []}, stock={"o/a": {"2022-03": [10, 5, 1]}, "o/b": {"2022-03": [4, 0, 0]}})
        rows, _ = HI.aggregate(CFG, TZ, ["2022-03"], inp)
        self.assertEqual(rows[0]["total_lines_of_code"], 20)
        inp["stock"]["o/b"] = None
        rows, _ = HI.aggregate(CFG, TZ, ["2022-03"], inp)
        self.assertIsNone(rows[0]["total_lines_of_code"])

    def test_imported_chat_adds_active_days_and_running_hours(self):
        t = ep(2025, 9, 3, 10)
        chat = [{"ts_ms": t * 1000, "elapsed_ms": 3600000}, {"ts_ms": (t + 100) * 1000, "elapsed_ms": None}]
        rows, _ = HI.aggregate(CFG, TZ, ["2025-09"], base_inputs([{"full": "o/a", "shared": False}], {"o/a": [crow("c1", ep(2025, 9, 4, 11))]}, chat=chat))
        r = rows[0]
        self.assertEqual((r["commit_days"], r["copilot_days"], r["active_days"]), (1, 1, 2))
        self.assertIsNone(r["copilot_running_h"])  # two disagreeing elapsed fields: not available (M5)
        self.assertEqual(r["copilot_chat_requests"], 2)
        self.assertGreater(r["est_hands_on_base_h"], 0)


class TestSessions(unittest.TestCase):
    MIN = 60

    def test_hand_computed_example(self):
        # events at minutes 0, 10, 100, 110, 400
        ts = [m * 60 for m in (0, 10, 100, 110, 400)]
        a = H.session_intervals(ts, 15, 5)  # sessions [0,10] [100,110] [400]
        self.assertEqual(a, [[-300, 600], [5700, 6600], [23700, 24000]])
        self.assertAlmostEqual(H.clip_hours(a, -1e9, 1e9), (15 + 15 + 5) / 60.0)
        b = H.session_intervals(ts, 100, 5)  # one session 0..110 plus [400]
        self.assertAlmostEqual(H.clip_hours(b, -1e9, 1e9), (115 + 5) / 60.0)
        c = H.session_intervals(ts, 15, 100)  # lead-in of 100 minutes reaches back: [-100,10] and [0,110] merge
        self.assertEqual(c, [[-6000, 6600], [18000, 24000]])
        self.assertAlmostEqual(H.clip_hours(c, -1e9, 1e9), (210 + 100) / 60.0)

    def test_clipping_to_month_and_order_of_levels(self):
        a, b = ep(2026, 1, 31, 23, 50), ep(2026, 2, 1, 0, 20)
        iv = H.session_intervals([a, b], 45, 10)  # 23:40 .. 00:20, 40 minutes in total
        jan = H.clip_hours(iv, ep(2026, 1, 1), ep(2026, 2, 1))
        feb = H.clip_hours(iv, ep(2026, 2, 1), ep(2026, 3, 1))
        self.assertAlmostEqual(jan, 20 / 60.0)
        self.assertAlmostEqual(feb, 20 / 60.0)

    def test_low_base_high_ordered_and_within_month(self):
        times = [ep(2024, 5, d, h) for d in range(1, 28) for h in (9, 10, 13, 22)]
        chat = [{"ts_ms": t * 1000, "elapsed_ms": None} for t in times]
        rows, _ = HI.aggregate(CFG, TZ, ["2024-05"], base_inputs([], {}, chat=chat))
        r = rows[0]
        self.assertTrue(r["est_hands_on_ok"])
        self.assertLessEqual(r["est_hands_on_low_h"], r["est_hands_on_base_h"])
        self.assertLessEqual(r["est_hands_on_base_h"], r["est_hands_on_high_h"])
        self.assertLessEqual(r["est_hands_on_high_h"], r["hours_in_month"])

    def test_month_length_across_daylight_saving_changes(self):
        rows, _ = HI.aggregate(CFG, TZ, ["2026-03", "2026-10", "2026-11"], base_inputs([], {}, end=dt.date(2026, 12, 31)))
        self.assertEqual([r["hours_in_month"] for r in rows], [743.0, 744.0, 721.0])
        # a session covering the whole of March is clipped to its true length
        iv = [[ep(2026, 3, 1) - 3600, ep(2026, 4, 1) + 3600]]
        lo, hi = H.month_bounds("2026-03", TZ)
        self.assertAlmostEqual(H.clip_hours(iv, lo, hi), 743.0)

    def test_partial_last_month_is_clipped_at_the_history_end(self):
        end = dt.date(2026, 6, 14)
        lo, hi = H.month_bounds("2026-06", TZ, end)
        self.assertEqual((hi - lo) / 3600.0, 14 * 24)
        self.assertIsNone(H.month_bounds("2026-07", TZ, end))
        self.assertEqual(H.history_end(CFG), end)


# ---------------------------------------------------------------- git scan on a real temporary repository
class TmpRepo:
    def __init__(self, test):
        self.dir = tmp(test)
        self.work = os.path.join(self.dir, "work")
        os.makedirs(self.work)
        self.g("init", "-q", "-b", "main")

    def g(self, *args, author=CFG["code_repos"]["owner_author_regex"].split("|")[0], a="2026-12-08T12:00:00-06:00", c=None):
        env = dict(os.environ, GIT_AUTHOR_NAME=author, GIT_AUTHOR_EMAIL="a" "@x.invalid", GIT_COMMITTER_NAME=author, GIT_COMMITTER_EMAIL="a" "@x.invalid",
                   GIT_AUTHOR_DATE=a, GIT_COMMITTER_DATE=c or a)
        p = subprocess.run([GIT, "-C", self.work] + list(args), capture_output=True, env=env, text=True)
        assert p.returncode == 0, p.stderr
        return p.stdout

    def commit(self, files, **kw):
        for path, text in files.items():
            fp = os.path.join(self.work, path)
            os.makedirs(os.path.dirname(fp), exist_ok=True)
            with open(fp, "w") as f:
                f.write(text)
        self.g("add", "-A")
        self.g("commit", "-q", "-m", "c", **kw)

    def clone_into(self, out, full):
        d = R.clone_dir(out, full)
        os.makedirs(os.path.dirname(d), exist_ok=True)
        subprocess.run([GIT, "clone", "-q", "--bare", self.work, d], check=True, capture_output=True)


class TestGitScan(unittest.TestCase):
    def test_commits_lines_owner_flag_placeholder_and_cache(self):
        r = TmpRepo(self)
        r.commit({"a.py": "1\n2\n3\n", "README.md": "w\nx\n"}, a="2022-03-10T12:00:00-06:00")
        r.commit({"a.py": "1\nX\n3\n4\n"}, author="someone else", a="2022-03-11T12:00:00-06:00")
        r.commit({"t/test_a.py": "t\n"}, a="2025-01-01T00:00:00+00:00")  # placeholder date
        out = tmp(self)
        r.clone_into(out, "o/r")
        repo = {"full": "o/r", "branch": "main", "empty": False}
        s = HG.scan_repo(CFG, TZ, out, repo, GIT)
        self.assertEqual(s["status"], "ok")
        rows = [HG.row_dict(x) for x in s["rows"]]
        self.assertEqual(len(rows), 3)
        by_at = sorted(rows, key=lambda d: d["at"])
        self.assertEqual([d["own"] for d in by_at], [1, 0, 1])
        self.assertEqual((by_at[0]["touched"], by_at[0]["add_code"], by_at[0]["add_docs"]), (3, 3, 2))
        self.assertEqual((by_at[0]["touched_l"], by_at[0]["fp"]), (3, 1))
        self.assertEqual((by_at[1]["touched"], by_at[1]["deleted"], by_at[1]["add_code"]), (2, 0, 2))  # X replaces 2, 4 added
        self.assertEqual(by_at[2]["add_test"], 1)
        # a second call with an unchanged head uses the stored file
        self.assertTrue(HG.scan_repo(CFG, TZ, out, repo, GIT)["cached"])
        # raw file holds no names, e-mail addresses or messages
        text = open(HG.commits_path(out, "o/r")).read()
        self.assertNotIn("someone", text)
        self.assertNotIn("x.invalid", text)
        rows_agg, extra = HI.aggregate(CFG, TZ, ["2022-03", "2024-12", "2025-01"], base_inputs([{"full": "o/r", "shared": False}], {"o/r": s["rows"]}))
        self.assertEqual(extra["placeholder_commits"], 1)
        self.assertEqual(rows_agg[0]["commits"], 2)  # own repository: every author
        self.assertEqual(rows_agg[0]["commits_owner_named"], 1)
        self.assertEqual(rows_agg[0]["lines_touched"], 5)

    def test_numstat_rename_forms(self):
        self.assertEqual(HG.numstat_path("src/{old => new}/a.py"), "src/new/a.py")
        self.assertEqual(HG.numstat_path("old.py => new.py"), "new.py")
        self.assertEqual(HG.numstat_path("{ => sub}/a.py"), "sub/a.py")
        self.assertEqual(HG.numstat_path("plain/a.py"), "plain/a.py")

    def test_author_and_committer_times_are_both_kept(self):
        r = TmpRepo(self)
        r.commit({"a.py": "1\n"}, a="2022-03-10T12:00:00-06:00", c="2022-04-02T09:00:00-05:00")
        out = tmp(self)
        r.clone_into(out, "o/r")
        s = HG.scan_repo(CFG, TZ, out, {"full": "o/r", "branch": "main", "empty": False}, GIT)
        d = HG.row_dict(s["rows"][0])
        self.assertEqual(H.day_of_epoch(d["at"], TZ), "2022-03-10")
        self.assertEqual(H.day_of_epoch(d["ct"], TZ), "2022-04-02")
        rows, _ = HI.aggregate(CFG, TZ, ["2022-03", "2022-04"], base_inputs([{"full": "o/r", "shared": False}], {"o/r": s["rows"]}))
        self.assertEqual([x["commits"] for x in rows], [1, 0])          # commits by author time
        self.assertEqual([x["lines_touched"] for x in rows], [1, 0])    # lines by author time (when the work was done)
        self.assertEqual([x["lines_touched_landed"] for x in rows], [0, 1])  # the landed view uses committer time


# ---------------------------------------------------------------- Copilot chat import
def vs_session(sid="sess-1", n=2, base_ms=1_780_000_000_000, elapsed=1500):
    reqs = []
    for i in range(n):
        reqs.append({"requestId": "r%d" % i, "timestamp": base_ms + i * 60000, "modelId": "copilot/auto", "elapsedMs": elapsed,
                     "message": {"text": "SECRET PROMPT %d" % i, "parts": []}, "response": [{"value": "SECRET REPLY"}]})
    return {"version": 3, "sessionId": sid, "creationDate": base_ms, "requests": reqs}


def tree_hash(root):
    h = hashlib.sha256()
    for dp, dn, fn in os.walk(root):
        dn.sort()
        for f in sorted(fn):
            p = os.path.join(dp, f)
            h.update(os.path.relpath(p, root).encode())
            with open(p, "rb") as fh:
                h.update(fh.read())
            h.update(str(os.stat(p).st_mtime_ns).encode())
    return h.hexdigest()


def make_user_folder(root, sessions_json=None, sessions_jsonl=None, empty_window=None, vscdb_sessions=None):
    """sessions_jsonl: list of (name, session dict, patch dicts)."""
    ws = os.path.join(root, "User", "workspaceStorage", "abc123")
    os.makedirs(os.path.join(ws, "chatSessions"))
    for name, s in (sessions_json or []):
        with open(os.path.join(ws, "chatSessions", name + ".json"), "w") as f:
            json.dump(s, f)
    for name, s, patches in (sessions_jsonl or []):
        with open(os.path.join(ws, "chatSessions", name + ".jsonl"), "w") as f:
            f.write(json.dumps({"kind": 0, "v": s}) + "\n")
            for p in patches:
                f.write(json.dumps(p) + "\n")
    if empty_window:
        d = os.path.join(root, "User", "globalStorage", "emptyWindowChatSessions")
        os.makedirs(d)
        for name, s in empty_window:
            with open(os.path.join(d, name + ".json"), "w") as f:
                json.dump(s, f)
    if vscdb_sessions is not None:
        con = sqlite3.connect(os.path.join(ws, "state.vscdb"))
        con.execute("CREATE TABLE ItemTable (key TEXT UNIQUE ON CONFLICT REPLACE, value BLOB)")
        con.execute("INSERT INTO ItemTable VALUES (?, ?)", ("interactive.sessions", json.dumps(vscdb_sessions)))
        con.execute("INSERT INTO ItemTable VALUES (?, ?)", ("secret.key", "TOKEN-VALUE"))
        con.commit()
        con.close()
    return os.path.join(root, "User")


class TestImportCopilot(unittest.TestCase):
    def test_jsonl_snapshot_plus_patches(self):
        base = 1_780_000_000_000
        snap = {"version": 3, "sessionId": "sj", "creationDate": base, "requests": []}
        r0 = {"requestId": "a", "timestamp": base, "modelId": "m1", "message": {"text": "hello there"}}
        patches = [
            {"kind": 2, "k": ["requests"], "v": [r0]},
            {"kind": 1, "k": ["requests", 0, "elapsedMs"], "v": 2500},
            {"kind": 2, "k": ["requests"], "v": [{"requestId": "b", "timestamp": base + 5000, "modelId": "m2", "message": {"text": "x"}}]},
            {"kind": 1, "k": ["requests", 1, "modelId"], "v": "m3"},
            {"kind": 9, "k": ["nonsense"], "v": 1},   # unknown kind is tolerated
            {"kind": 1, "k": ["no", "such", "path"], "v": 1},  # a patch that cannot apply is tolerated
        ]
        out = tmp(self)
        src = make_user_folder(tmp(self), sessions_jsonl=[("s1", snap, patches)])
        st = CI.import_folder(src, "mac-old", out)
        self.assertEqual((st["requests"], st["new_requests"], st["bad_lines"]), (2, 2, 2))
        d = H.load_json(os.path.join(CI.chat_dir(out), "mac-old.json"))
        self.assertEqual([r["model"] for r in d["requests"]], ["m1", "m3"])
        self.assertEqual(d["requests"][0]["elapsed_ms"], 2500)
        self.assertIsNone(d["requests"][1]["elapsed_ms"])
        self.assertEqual(d["requests"][0]["prompt_chars"], len("hello there"))

    def test_json_file_empty_window_and_vscdb_and_no_text_in_output(self):
        out = tmp(self)
        old = {"sessionId": "old-1", "creationDate": 1_700_000_000_000, "requests": [
            {"message": {"text": "OLD SECRET"}, "timestamp": 1_700_000_100_000, "providerRequestId": "p1"}]}
        src = make_user_folder(tmp(self), sessions_json=[("s2", vs_session("sA"))], empty_window=[("e1", vs_session("sE", n=1, base_ms=1_781_000_000_000))],
                               vscdb_sessions=[old])
        before = tree_hash(src)
        st = CI.import_folder(src, "label1", out)
        self.assertEqual(tree_hash(src), before)  # the source is not changed
        self.assertEqual((st["files"], st["vscdb_files"], st["vscdb_sessions"]), (2, 1, 1))
        self.assertEqual(st["new_requests"], 4)
        with open(os.path.join(CI.chat_dir(out), "label1.json")) as fh:
            text = fh.read()
        for bad in ("SECRET", "TOKEN", "abc123", "workspaceStorage"):
            self.assertNotIn(bad, text)
        priv = CI.private_dir(out, "label1")
        self.assertEqual(stat.S_IMODE(os.stat(priv).st_mode), 0o700)
        n = 0
        for dp, dn, fn in os.walk(priv):
            self.assertEqual(stat.S_IMODE(os.stat(dp).st_mode), 0o700)
            for f in fn:
                n += 1
                self.assertEqual(stat.S_IMODE(os.stat(os.path.join(dp, f)).st_mode), 0o600)
        self.assertGreaterEqual(n, 3)
        self.assertFalse(any(f.endswith(".vscdb") for dp, dn, fn in os.walk(priv) for f in fn))  # the database itself is never copied

    def test_dedupe_across_labels_and_within_a_label(self):
        out = tmp(self)
        a = make_user_folder(tmp(self), sessions_json=[("one", vs_session("sA", n=3))])
        b = make_user_folder(tmp(self), sessions_json=[("one", vs_session("sA", n=3)), ("two", vs_session("sB", n=2, base_ms=1_790_000_000_000)),
                                                       ("twocopy", vs_session("sB", n=2, base_ms=1_790_000_000_000))])
        self.assertEqual(CI.import_folder(a, "first", out)["new_requests"], 3)
        st = CI.import_folder(b, "second", out)
        self.assertEqual(st["new_requests"], 2)
        self.assertEqual(st["duplicates"], 3 + 2)
        ids = [r["id"] for _, r in CI.load_all(out)]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 5)
        # importing the same label again is idempotent
        CI.import_folder(b, "second", out)
        self.assertEqual(len(CI.load_all(out)), 5)

    def test_missing_folder_and_bad_label(self):
        out = tmp(self)
        with self.assertRaises(CI.ImportError_):
            CI.import_folder(os.path.join(out, "nope"), "x", out)
        with self.assertRaises(CI.ImportError_):
            CI.import_folder(out, "../bad", out)

    def test_cli_exit_2_for_missing_folder(self):
        import usage_report as U
        out = tmp(self)
        code = U.main(["--out", out, "import-copilot", "--path", os.path.join(out, "missing"), "--label", "x"])
        self.assertEqual(code, 2)

    def test_privacy_scan_skips_the_private_folder_only(self):
        import usage_report as U
        out = tmp(self)
        src = make_user_folder(tmp(self), sessions_json=[("s", {"sessionId": "z", "requests": [{"timestamp": 1_780_000_000_000, "requestId": "q", "message": {"text": "mail me at someone" "@example.com /Users" "/me"}}]})])
        CI.import_folder(src, "l", out)
        self.assertEqual(U.privacy_scan(out), [])  # prompts live only under history/private, which is excluded by design
        with open(os.path.join(CI.private_dir(out, "l"), os.path.relpath(
                os.path.join(src, "workspaceStorage", "abc123", "chatSessions", "s.json"), src))) as fh:
            self.assertIn("example.com", fh.read())


# ---------------------------------------------------------------- page
def tiny_week(label):
    return dict(M.compute_week(label, {"usage": [], "tools": [], "results": [], "humans": [], "gaps": []}, CFG, TZ, None, None), generated="x")


def synthetic_history():
    months = ["2025-12", "2026-01"]
    t = ep(2025, 12, 5, 12)
    rows, extra = HI.aggregate(CFG, TZ, months, base_inputs([{"full": "o/a", "shared": False}], {"o/a": [crow("a1", t, touched=10, code=10)]}))
    return {"about": {"period": {"first_month": "2021-11", "last_month": "2026-06", "last_day": "2026-06-14", "months": 56},
                      "caveats": ["A caveat."], "estimate_settings": {"sessions_gap_min": CFG["history"]["sessions"]["gap_min"],
                                                                      "sessions_lead_in_min": CFG["history"]["sessions"]["lead_in_min"],
                                                                      "bulk_commit_added_lines": 5000},
                      "stock_duplicate_effect": {"difference": 0}, "first_month_with_billing_data": None},
            "monthly": rows, "yearly": HI.yearly_rows(rows)}


class TestPage(unittest.TestCase):
    def pages(self):
        w50, w49 = tiny_week("2026-W50"), tiny_week("2026-W49")
        tr = M.trend({"2026-W49": w49, "2026-W50": w50}, "2026-W50")
        return render.render_week(w50, tr), render.render_week(w50, tr, synthetic_history()), render.render_week(w50, tr, None)

    def test_section_absent_without_data_and_present_with(self):
        without, with_h, none = self.pages()
        self.assertNotIn("Before Claude Code", without)
        self.assertEqual(without, none)
        self.assertIn("Before Claude Code (Nov 2021 to Jun 14, 2026)", with_h)
        self.assertEqual(RH.section(None), "")
        self.assertEqual(RH.section({}), "")
        self.assertNotIn("<script", with_h.lower())

    def test_trend_table_is_byte_identical_with_and_without_history(self):
        without, with_h, _ = self.pages()
        rx = re.compile(r"<h2>Trend, last 8 weeks</h2>.*?</table></div>.*?(?=<h2>)", re.S)
        a, b = rx.search(without), rx.search(with_h)
        self.assertTrue(a and b)
        self.assertEqual(a.group(0), b.group(0))
        self.assertIn("All time", a.group(0))

    def test_estimates_are_visibly_and_verbally_distinct(self):
        _, with_h, _ = self.pages()
        sec = with_h[with_h.index('<section class="hist">'):with_h.index("</section>")]
        self.assertIn('class="est"', sec)
        self.assertIn("Estimates: base figure, then low to high", sec)
        self.assertIn("not available", sec)

    def test_usd_is_always_in_thousands(self):
        _, with_h, _ = self.pages()
        sec = with_h[with_h.index('<section class="hist">'):with_h.index("</section>")]
        for m in re.finditer(r"\$[\d,]+(?:\.\d+)?", sec):
            self.assertEqual(sec[m.end()], "k")


# ---------------------------------------------------------------- methodology page
def denylist(cfg):
    """Words that must never appear: built from the configuration at test time, plus generic patterns."""
    cr = cfg["code_repos"]
    words = {cr["owner"]}
    for full in cr.get("extra", []) + cr.get("shared_repos", []):
        words.update(full.split("/"))
    for names in cr.get("groups", {}).values():
        words.update(names)
    for rule in cfg.get("project_rules", []):
        words.update([rule["name"], rule["contains"]])
    words.update(x for x in cr["owner_author_regex"].split("|"))
    if os.path.exists(ST.OWN):  # elsewhere a login such as "page" would be found in ordinary text
        words.update([getpass.getuser(), os.path.basename(os.path.expanduser("~")), socket.gethostname().split(".")[0]])  # derived at run time: no real name is written in this file
    ordinary = {"page", "user", "claude", "code", "home", "work", "admin", "test", "data"}  # login names that are also words of the page
    return sorted(w for w in words if len(w) >= 4 and w.lower() not in ordinary)


GENERIC = [re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}"), re.compile(r"/Users" r"/"), re.compile(r"/home/[a-z]"),
           re.compile(r"\b(?:10|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d+\.\d+(?:\.\d+)?\b"), re.compile(r"\.(?:lan|local|internal|home\.arpa)\b"),
           re.compile(r"private-tmp|scratch/|TMP/")]


def leaks(page, cfg):
    low = page.lower()
    found = [w for w in denylist(cfg) if re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(w.lower()), low)]
    found += [rx.pattern for rx in GENERIC if rx.search(page)]
    return found


class TestMethodology(unittest.TestCase):
    def test_page_is_static_light_dark_and_self_contained(self):
        page = MT.render(CFG)
        low = page.lower()
        self.assertNotIn("<script", low)
        self.assertNotIn("http://", low)
        self.assertNotRegex(low, r"<link[^>]+href|src=\"http|@import|url\(")
        self.assertIn("prefers-color-scheme:dark", page)
        self.assertIn("<svg", page)
        self.assertNotIn("\u2014", page)  # no em dash
        self.assertNotIn("\u2013", page)

    def test_page_holds_no_leak(self):
        self.assertEqual(leaks(MT.render(CFG), CFG), [])
        self.assertEqual(leaks(MT.render(PUBLIC), ST.load()), [])  # against the private settings too, where they exist

    def test_only_known_tags_so_no_placeholder_is_swallowed(self):
        known = set("html head meta title style body main h1 h2 h3 p ul li table thead tbody tr th td pre code strong em br div span svg g rect path line text tspan defs marker polygon".split())
        tags = set(re.findall(r"</?([a-zA-Z][a-zA-Z0-9]*)", MT.render(CFG)))
        self.assertEqual(tags - known, set())
        self.assertIn("workspaceStorage/&lt;folder id&gt;/chatSessions", MT.render(CFG))

    def test_leak_check_catches_a_planted_leak(self):
        page = MT.render(CFG)
        for planted in (CFG["code_repos"]["owner"], "someone" "@example.org", "/Users" "/somebody/x", "10.1" ".2.3", CFG["code_repos"]["shared_repos"][0].split("/")[1]):
            self.assertTrue(leaks(page.replace("</main>", "<p>%s</p></main>" % planted), CFG), planted)

    def test_page_values_come_from_the_config(self):
        cfg2 = json.loads(json.dumps(CFG))
        cfg2["history"]["sessions"]["gap_min"]["base"] = 77
        cfg2["hands_on"]["typing_chars_per_min"] = 123
        cfg2["history"]["bulk_commit_added_lines"] = 4321
        page = MT.render(cfg2)
        self.assertIn("<td>77</td>", page)
        self.assertIn("123 characters a minute", page)
        self.assertIn("4,321", page)
        self.assertNotEqual(page, MT.render(CFG))

    def test_committed_page_is_up_to_date_with_the_config(self):
        self.assertTrue(os.path.exists(MT.PAGE), "docs/methodology.html is missing: run `python3 usage_report.py methodology`")
        with open(MT.PAGE) as f:
            self.assertEqual(f.read(), MT.render(PUBLIC), "docs/methodology.html is out of date: run `python3 usage_report.py methodology`")


if __name__ == "__main__":
    unittest.main()


class TestWeeklyIntegration(unittest.TestCase):
    def test_history_failure_warns_and_never_blocks_or_damages_the_weekly_report(self):
        import usage_report as U
        out = tmp(self)
        H.atomic_json(os.path.join(out, "code", "repos.json"), [{"full": "o/r", "branch": "main", "empty": False, "group": "other", "shared": False}])
        page = os.path.join(out, "reports", "2026-W50.html")
        os.makedirs(os.path.dirname(page))
        with open(page, "w") as f:
            f.write("weekly page")
        orig = HI.build_history
        HI.build_history = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
        self.addCleanup(lambda: setattr(HI, "build_history", orig))
        code = U.weekly_history_step(CFG, out, TZ, False, [])
        self.assertEqual(code, 3)
        with open(page) as f:
            self.assertEqual(f.read(), "weekly page")

    def test_no_repository_list_is_not_a_weekly_failure(self):
        import usage_report as U
        self.assertEqual(U.weekly_history_step(CFG, tmp(self), TZ, False, []), 0)

    def test_history_command_refuses_without_repository_list(self):
        import usage_report as U
        self.assertEqual(U.main(["--out", tmp(self), "history", "--no-github"]), 2)

    def test_full_history_run_with_a_fake_gh_is_clean_and_idempotent(self):
        """history with fake gh answers: exit 0 data, then a second run makes no call for a closed period and writes the same data."""
        r = TmpRepo(self)
        r.commit({"a.py": "1\n2\n"}, a="2022-03-10T12:00:00-06:00")
        out = tmp(self)
        r.clone_into(out, "o/r")
        H.atomic_json(os.path.join(out, "code", "repos.json"), [{"full": "o/r", "branch": "main", "empty": False, "group": "other", "shared": False}])
        gh = FakeGh({"year=2026&month=3": {"usageItems": [{"grossQuantity": 4, "model": "m", "grossAmount": 0.16, "netAmount": 0}]}})

        def gql(q, v):
            if "contributionsCollection" in q:
                return {"user": {"contributionsCollection": {"totalCommitContributions": 1, "restrictedContributionsCount": 0,
                                                             "commitContributionsByRepository": [{"repository": {"nameWithOwner": "o/r"}, "contributions": {"totalCount": 1}}]}}}
            return {"search": {"issueCount": 2}}
        kw = dict(today=dt.date(2026, 12, 19), gh_bin="gh", login="<login>", rest_runner=gh, gql=gql, git_bin=GIT, progress=False)
        cfg = dict(CFG, week_numbering={"first_week": "2022-W10"})
        d1, s1, m1 = HI.build_history(cfg, out, TZ, **kw)
        self.assertEqual((s1, m1), (0, []))
        self.assertEqual(d1["about"]["first_activity"], {"day": "2022-03-10", "week": "2022-W10", "week_1_in_use": "2022-W10"})
        first_calls = len(gh.calls)
        self.assertGreater(first_calls, 20)
        row = [x for x in d1["monthly"] if x["month"] == "2022-03"][0]
        self.assertEqual((row["commits"], row["contributions_in_scope"], row["prs_merged"]), (1, 1, 2))
        mar = [x for x in d1["monthly"] if x["month"] == "2026-03"][0]
        self.assertEqual((mar["copilot_premium_requests"], mar["copilot_source"]), (4, "premium_request_monthly"))
        self.assertIsNone([x for x in d1["monthly"] if x["month"] == "2022-03"][0]["copilot_premium_requests"])  # before billing data exists
        gh.calls.clear()
        d2, s2, _ = HI.build_history(cfg, out, TZ, **kw)
        self.assertEqual(s2, 0)
        self.assertEqual(len([c for c in gh.calls if "&month=" in c and "&day=" not in c]), 2)  # only the current and previous month
        self.assertFalse(any("month=3" in c for c in gh.calls))
        for d in (d1, d2):
            d["about"].pop("generated")
        self.assertEqual(d1, d2)


class TestRound2(unittest.TestCase):
    """Gaps G1 to G5 of validation round 1."""

    def test_g1_bot_split_and_whose_work(self):
        t = ep(2026, 2, 3, 10)
        own = [crow("b1", t, own=0, kind=1, touched=5, code=5), crow("b2", t + 600, own=0, kind=1, touched=5, code=5),
               crow("h1", t + 7200, own=1, touched=2, code=2), crow("x1", t + 9000, own=0, kind=2, touched=1, code=1),
               crow("o1", t + 20000, own=0, kind=0, touched=3, code=3)]
        shared = [crow("s1", t + 30, own=0, touched=100, code=100), crow("s2", t + 40, own=1, touched=4, code=4)]
        repos = [{"full": "o/own", "shared": False}, {"full": "o/sh", "shared": True}]
        rows, _ = HI.aggregate(CFG, TZ, ["2026-02"], base_inputs(repos, {"o/own": own, "o/sh": shared}))
        r = rows[0]
        self.assertEqual((r["commits"], r["commits_ai_builder_bots"], r["commits_other"], r["commits_owner_named"], r["commits_all_authors"]), (6, 2, 4, 2, 7))
        self.assertEqual(r["lines_touched"], 5 + 5 + 2 + 1 + 3 + 4)
        self.assertEqual(r["active_days"], 1)

    def test_g1_low_hands_on_leaves_bot_commits_out(self):
        # a bot commit sits alone, far from the human ones: only base and high see it as an event
        t = ep(2026, 2, 3, 10)
        rows_in = [crow("h1", t, own=1), crow("b1", t + 5 * 3600, own=0, kind=1)]
        rows, _ = HI.aggregate(CFG, TZ, ["2026-02"], base_inputs([{"full": "o/own", "shared": False}], {"o/own": rows_in}))
        r = rows[0]
        g, l = CFG["history"]["sessions"]["gap_min"], CFG["history"]["sessions"]["lead_in_min"]
        self.assertAlmostEqual(r["est_hands_on_low_h"], l["low"] / 60.0)                 # one human event: just the lead-in
        self.assertAlmostEqual(r["est_hands_on_base_h"], 2 * l["base"] / 60.0)          # two separate sessions, each only its lead-in
        self.assertTrue(r["est_hands_on_ok"])
        self.assertLessEqual(r["est_hands_on_low_h"], r["est_hands_on_base_h"])

    def test_g1_author_kind_and_bot_like_accounts(self):
        self.assertEqual(HG.author_kind("gpt-engineer-app[bot]", CFG), 1)
        self.assertEqual(HG.author_kind("GPT-Engineer-App[bot]", CFG), 1)
        self.assertEqual(HG.author_kind("github-actions[bot]", CFG), 2)
        self.assertEqual(HG.author_kind("Some Person", CFG), 0)
        self.assertTrue(HG.BOT_LIKE.search("release-agent"))

    def test_g2_branch_work_counts_when_written_and_landed_view_is_kept(self):
        a, b = ep(2022, 3, 10, 12), ep(2023, 1, 5, 12)
        rows_in = [crow("c1", a, touched=40, code=40, fp=0, touched_l=0), crow("c2", a + 3600, touched=30, code=30, fp=0, touched_l=0),
                   crow("m1", b - 5, ct=b, merge=1, fp=1, touched=0, touched_l=70, deleted_l=3)]
        rows, _ = HI.aggregate(CFG, TZ, ["2022-03", "2023-01"], base_inputs([{"full": "o/a", "shared": False}], {"o/a": rows_in}))
        self.assertEqual([r["lines_touched"] for r in rows], [70, 0])
        self.assertEqual([r["lines_touched_landed"] for r in rows], [0, 70])
        self.assertEqual([r["lines_deleted_landed"] for r in rows], [0, 3])
        self.assertEqual([r["commits"] for r in rows], [2, 0])  # the merge commit is not a commit event
        self.assertGreater(rows[0]["est_equivalent_hours_base"], 0)  # the equivalent estimate follows the commit-level view
        self.assertEqual(rows[1]["est_equivalent_hours_base"], 0)

    def test_g2_real_branch_and_merge(self):
        r = TmpRepo(self)
        r.commit({"base.py": "x\n"}, a="2022-01-02T12:00:00-06:00")
        r.g("checkout", "-q", "-b", "feat")
        r.commit({"f.py": "1\n2\n3\n"}, a="2022-03-10T12:00:00-06:00")
        r.commit({"f.py": "1\n2\n3\n4\n5\n"}, a="2022-03-11T12:00:00-06:00")
        r.g("checkout", "-q", "main")
        r.g("merge", "-q", "--no-ff", "-m", "m", "feat", a="2023-01-05T12:00:00-06:00")
        out = tmp(self)
        r.clone_into(out, "o/r")
        s = HG.scan_repo(CFG, TZ, out, {"full": "o/r", "branch": "main", "empty": False}, GIT)
        d = [HG.row_dict(x) for x in s["rows"]]
        branch = [x for x in d if x["fp"] == 0]
        self.assertEqual(len(branch), 2)
        self.assertEqual(sorted(x["touched"] for x in branch), [2, 3])
        merge = [x for x in d if x["merge"]][0]
        self.assertEqual(merge["touched_l"], 5)  # the merge lands the net 5 lines of the branch
        rows, _ = HI.aggregate(CFG, TZ, ["2022-03", "2023-01"], base_inputs([{"full": "o/r", "shared": False}], {"o/r": s["rows"]}))
        self.assertEqual([x["lines_touched"] for x in rows], [5, 0])
        self.assertEqual([x["lines_touched_landed"] for x in rows], [0, 5])

    def test_g2_commit_on_a_side_branch_dropped_by_a_merge_is_still_counted(self):
        # a merge that is identical to the main parent (merge -s ours) hides the side branch from default history simplification
        r = TmpRepo(self)
        r.commit({"base.py": "x\n"}, a="2022-01-02T12:00:00-06:00")
        r.g("checkout", "-q", "-b", "side")
        r.commit({"s.py": "1\n2\n3\n4\n"}, a="2022-03-10T12:00:00-06:00")
        r.g("checkout", "-q", "main")
        r.commit({"m.py": "y\n"}, a="2022-03-11T12:00:00-06:00")
        r.g("merge", "-q", "-s", "ours", "--no-ff", "-m", "m", "side", a="2022-03-12T12:00:00-06:00")
        out = tmp(self)
        r.clone_into(out, "o/r")
        s = HG.scan_repo(CFG, TZ, out, {"full": "o/r", "branch": "main", "empty": False}, GIT)
        d = {x["at"]: x for x in map(HG.row_dict, s["rows"]) if not x["merge"]}
        self.assertEqual(sorted(x["touched"] for x in d.values()), [1, 1, 4])

    def test_g3_recorded_billing_priority_and_zero_rules(self):
        rec = {"month": "2026-03", "requests": 146.0, "gross_usd": 5.84, "net_usd": 0, "by_model": {"m": 146}, "observed": "2026-12-16"}
        api_empty = {"monthly_ok": True, "yearly_ok": False, "monthly": {"requests": 0, "gross": 0, "net": 0, "by_model": {}, "days": None}, "yearly": None, "recorded": rec}
        r = HI.resolve_billing("2026-03", api_empty, "2025-07", "2026-06")
        self.assertEqual((r["source"], r["requests"], r["observed"]), ("recorded_by_hand", 146.0, "2026-12-16"))  # an API zero does not beat it
        api_full = dict(api_empty, monthly={"requests": 150, "gross": 6, "net": 0, "by_model": {"a": 150}, "days": None})
        self.assertEqual(HI.resolve_billing("2026-03", api_full, "2025-07", "2026-06")["source"], "premium_request_monthly")
        rec0 = dict(rec, requests=0.0, gross_usd=0)
        only = {"monthly_ok": False, "yearly_ok": False, "monthly": None, "yearly": None, "recorded": dict(rec0, month="2026-07")}
        z = HI.resolve_billing("2026-07", only, "2025-07", "2026-06")
        self.assertEqual((z["source"], z["reported_zero"], z["caveat"]), ("recorded_by_hand", True, True))
        self.assertIsNone(HI.resolve_billing("2025-01", only, "2025-07", "2026-06"))

    def test_g3_import_recorded_is_stored_with_provenance_and_never_replaced_by_less(self):
        out = tmp(self)
        f = os.path.join(out, "rec.json")
        with open(f, "w") as fh:
            json.dump({"observed": "2026-12-16", "source": "written by hand", "months": [{"month": "2025-07", "requests": 93, "gross_usd": 3.72, "net_usd": 3.72, "by_model": None},
                                                                                           {"month": "2025-08", "requests": 57, "gross_usd": 2.28, "net_usd": 0, "by_model": {"m": 57}}]}, fh)
        n, act = HF.import_recorded(out, f)
        self.assertEqual((n, act), (2, "written"))
        stored = H.load_json(os.path.join(HF.billing_paths(out), [f for f in os.listdir(HF.billing_paths(out)) if f.startswith("recorded-2026-12-16")][0]))
        self.assertEqual((stored["endpoint"], stored["params"], stored["body"]["source"]), ("recorded by hand", {"observed": "2026-12-16"}, "written by hand"))
        self.assertEqual(HF.import_recorded(out, f), (2, "replaced"))  # the same file again changes nothing
        self.assertEqual(HF.recorded_by_month(out)["2025-07"]["requests"], 93)
        self.assertEqual(len([x for x in os.listdir(HF.billing_paths(out)) if x.startswith("recorded-")]), 1)
        b = HF.month_from_billing(out, "2025-08", HF.recorded_by_month(out))
        self.assertEqual(HI.resolve_billing("2025-08", b, "2025-07", "2026-06")["source"], "recorded_by_hand")

    def test_g3_page_names_the_source(self):
        rows, _ = HI.aggregate(CFG, TZ, ["2025-08"], base_inputs([], {}, billing={"2025-08": {"monthly_ok": False, "yearly_ok": False, "monthly": None, "yearly": None,
                               "recorded": {"month": "2025-08", "requests": 57.0, "gross_usd": 2.28, "net_usd": 0.0, "by_model": None, "observed": "2026-12-16"}}}))
        self.assertEqual((rows[0]["copilot_source"], rows[0]["copilot_source_note"]), ("recorded_by_hand", "recorded by hand on 2026-12-16"))
        self.assertIn("\u2020", RH.copilot_req(rows[0]))

    def test_g4_scope_detection(self):
        hdr = lambda s: (lambda cmd: subprocess.CompletedProcess(cmd, 0, "HTTP/2.0 200 OK\nX-Oauth-Scopes: %s\n\n{}" % s, ""))
        self.assertEqual(HF.token_scopes("gh", hdr("repo, read:org, workflow")), {"repo", "read:org", "workflow"})
        self.assertTrue(HF.lacks_user_scope(HF.token_scopes("gh", hdr("repo, read:org"))))
        self.assertFalse(HF.lacks_user_scope(HF.token_scopes("gh", hdr("repo, user"))))
        self.assertFalse(HF.lacks_user_scope(HF.token_scopes("gh", hdr("repo, read:user"))))
        self.assertIsNone(HF.token_scopes("gh", lambda cmd: subprocess.CompletedProcess(cmd, 0, "HTTP/2.0 200 OK\n\n{}", "")))
        self.assertFalse(HF.lacks_user_scope(None))  # unknown: nothing is assumed

    def _gql(self, n):
        return lambda q, v: {"user": {"contributionsCollection": {"totalCommitContributions": n, "restrictedContributionsCount": 0, "commitContributionsByRepository": []}}}

    def test_g4_limited_answers_are_marked_and_replaced_by_a_later_full_one_even_if_smaller(self):
        out = tmp(self)
        end = dt.date(2026, 6, 14)
        HF.contrib_job("gh", out, "<login>", "2022-03", TZ, end, set(), self._gql(5), None, limited=True)
        p = os.path.join(HF.gh_dir(out), "contrib-2022-03.json")
        self.assertTrue(H.load_json(p)["limited"])
        # a full answer replaces it although it is smaller
        res = HF.contrib_job("gh", out, "<login>", "2022-03", TZ, end, set(), self._gql(2), None, limited=False)
        self.assertEqual(res["action"], "replaced")
        a = H.load_json(p)
        self.assertFalse(a["limited"])
        self.assertEqual(a["body"]["total_commits"], 2)
        # a later limited answer never replaces a full one
        res = HF.contrib_job("gh", out, "<login>", "2022-03", TZ, end, set(), self._gql(9), None, limited=True)
        self.assertEqual(res["action"], "kept")
        self.assertEqual(H.load_json(p)["body"]["total_commits"], 2)

    def test_g4_answer_stored_before_scopes_were_recorded_counts_as_limited(self):
        self.assertTrue(HF.is_limited({"status": "ok"}))
        self.assertFalse(HF.is_limited({"status": "ok", "limited": False}))

    def test_g4_limited_months_are_not_available_in_the_data(self):
        inp = base_inputs([{"full": "o/a", "shared": False}], {"o/a": [crow("a1", ep(2022, 3, 10, 12))]})
        inp["contrib"] = {"2022-03": {"limited": True}}
        rows, _ = HI.aggregate(CFG, TZ, ["2022-03"], inp)
        r = rows[0]
        self.assertIsNone(r["contributions_total"])
        self.assertIsNone(r["contributions_outside_scope"])
        self.assertIn("user scope", r["contributions_status"])
        self.assertEqual(r["commits"], 1)

    def test_g4_fetch_skips_still_limited_closed_months_and_refetches_when_scope_returns(self):
        out = tmp(self)
        calls = []

        def gql(q, v):
            calls.append(1)
            return self._gql(1)(q, v) if "contributionsCollection" in q else {"search": {"issueCount": 0}}
        today = dt.date(2026, 12, 19)
        HF.fetch_github_counts(CFG, out, "gh", "<login>", TZ, ["2022-03"], today, set(), gql=gql, limited=True)
        n1 = len(calls)
        HF.fetch_github_counts(CFG, out, "gh", "<login>", TZ, ["2022-03"], today, set(), gql=gql, limited=True)
        self.assertEqual(len(calls), n1)  # nothing new: the answer would be the same partial one
        HF.fetch_github_counts(CFG, out, "gh", "<login>", TZ, ["2022-03"], today, set(), gql=gql, limited=False)
        self.assertEqual(len(calls), n1 + 1)  # only the limited contribution answer is fetched again
        self.assertFalse(H.load_json(os.path.join(HF.gh_dir(out), "contrib-2022-03.json"))["limited"])

    def test_g4_weekly_exit_code_ignores_a_permission_only_problem(self):
        import usage_report as U
        out = tmp(self)
        H.atomic_json(os.path.join(out, "code", "repos.json"), [{"full": "o/r", "branch": "main", "empty": False, "group": "other", "shared": False}])
        orig = HI.safe_build
        self.addCleanup(lambda: setattr(HI, "safe_build", orig))
        data = {"about": {"permission_only_degraded": True}, "monthly": []}
        HI.safe_build = lambda *a, **k: (data, 3, ["billing not available from GitHub (auth)"])
        self.assertEqual(U.weekly_history_step(CFG, out, TZ, True, []), 0)
        data2 = {"about": {"permission_only_degraded": False}, "monthly": []}
        HI.safe_build = lambda *a, **k: (data2, 3, ["something else failed"])
        self.assertEqual(U.weekly_history_step(CFG, out, TZ, True, []), 3)

    def test_g4_build_history_flags_permission_and_page_shows_it(self):
        r = TmpRepo(self)
        r.commit({"a.py": "1\n"}, a="2022-03-10T12:00:00-06:00")
        out = tmp(self)
        r.clone_into(out, "o/r")
        H.atomic_json(os.path.join(out, "code", "repos.json"), [{"full": "o/r", "branch": "main", "empty": False, "group": "other", "shared": False}])
        calls = []

        def runner(cmd):
            calls.append(cmd[-1])
            if cmd[-1] == "user":
                return subprocess.CompletedProcess(cmd, 0, "HTTP/2.0 200 OK\nX-Oauth-Scopes: repo, read:org\n\n{}", "")
            return subprocess.CompletedProcess(cmd, 1, "", 'gh: This API operation needs the "user" scope. (HTTP 404)')
        gql = lambda q, v: self._gql(3)(q, v) if "contributionsCollection" in q else {"search": {"issueCount": 1}}
        d, status, msgs = HI.build_history(CFG, out, TZ, today=dt.date(2026, 12, 19), gh_bin="gh", login="<login>", rest_runner=runner, gql=gql, git_bin=GIT, progress=False)
        self.assertEqual(status, 3)
        self.assertTrue(d["about"]["permission_only_degraded"])
        self.assertTrue(all(m["contributions_total"] is None for m in d["monthly"]))
        self.assertTrue(any("user scope" in n for n in d["about"]["notices"]))
        self.assertIn("user scope", RH.section(d))
        # the same run with a full sign-in is clean on permissions and the contribution counts appear
        out2 = tmp(self)
        r.clone_into(out2, "o/r")
        H.atomic_json(os.path.join(out2, "code", "repos.json"), [{"full": "o/r", "branch": "main", "empty": False, "group": "other", "shared": False}])
        runner2 = lambda cmd: subprocess.CompletedProcess(cmd, 0, ("HTTP/2.0 200 OK\nX-Oauth-Scopes: repo, user\n\n{}" if cmd[-1] == "user" else json.dumps({"usageItems": []})), "")
        d2, s2, _ = HI.build_history(CFG, out2, TZ, today=dt.date(2026, 12, 19), gh_bin="gh", login="<login>", rest_runner=runner2, gql=gql, git_bin=GIT, progress=False)
        self.assertEqual(s2, 0)
        self.assertEqual([m for m in d2["monthly"] if m["month"] == "2022-03"][0]["contributions_total"], 3)

    def test_methodology_names_the_new_rules(self):
        page = MT.render(PUBLIC)
        for word in ("AI app-builder", "recorded by hand", "user scope", "author time", "landed"):
            self.assertIn(word, page)


class TestRound3(unittest.TestCase):
    """Problems found in a review, one test for each."""

    # ---- H1
    def _src(self, n, sid="sa", ws="a", base=1_750_000_000_000):
        root = tmp(self)
        d = os.path.join(root, "workspaceStorage", ws, "chatSessions")
        os.makedirs(d)
        with open(os.path.join(d, "s.json"), "w") as f:
            json.dump({"sessionId": sid, "requests": [{"requestId": "r%d" % i, "timestamp": base + i * 60000, "message": {"text": "hi"}} for i in range(n)]}, f)
        return root

    def _rows(self, out, label):
        return len(H.load_json(os.path.join(CI.chat_dir(out), label + ".json"))["requests"])

    def test_h1_reimport_from_an_empty_folder_is_refused_and_keeps_the_rows(self):
        out = tmp(self)
        CI.import_folder(self._src(5), "old-mac", out)
        empty = tmp(self)
        os.makedirs(os.path.join(empty, "workspaceStorage"))
        with self.assertRaises(CI.ImportError_):
            CI.import_folder(empty, "old-mac", out)
        self.assertEqual(self._rows(out, "old-mac"), 5)
        import usage_report as U
        import contextlib
        import io
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(U.main(["--out", out, "import-copilot", "--path", empty, "--label", "old-mac"]), 2)

    def test_h1_unreadable_subfolder_is_counted_keeps_rows_and_exits_3(self):
        out = tmp(self)
        src = self._src(5)
        CI.import_folder(src, "old-mac", out)
        bad = os.path.join(src, "workspaceStorage", "b")
        os.makedirs(bad)
        os.chmod(bad, 0)
        self.addCleanup(lambda: os.chmod(bad, 0o755))
        st = CI.import_folder(src, "old-mac", out)
        self.assertEqual(st["folders_unreadable"], 1)
        self.assertTrue(st["partial"])
        self.assertEqual(self._rows(out, "old-mac"), 5)
        import usage_report as U
        import contextlib
        import io
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(U.main(["--out", out, "import-copilot", "--path", src, "--label", "old-mac"]), 3)

    def test_h1_labels_differing_in_case_are_one_label(self):
        out = tmp(self)
        src = self._src(5)
        CI.import_folder(src, "old-mac", out)
        CI.import_folder(src, "Old-Mac", out)
        self.assertEqual(os.listdir(CI.chat_dir(out)), ["old-mac.json"])
        self.assertEqual(self._rows(out, "old-mac"), 5)

    def test_h1_import_merges_and_never_shrinks(self):
        out = tmp(self)
        CI.import_folder(self._src(5), "m", out)
        st = CI.import_folder(self._src(2, sid="sb", ws="b", base=1_760_000_000_000), "m", out)  # VS Code deleted the first session meanwhile
        self.assertEqual((self._rows(out, "m"), st["new_requests"], st["stored_requests"]), (7, 2, 7))

    # ---- H2
    def test_h2_unreadable_clone_keeps_stored_rows_and_says_so(self):
        r = TmpRepo(self)
        r.commit({"a.py": "1\n"}, a="2022-03-10T12:00:00-06:00")
        out = tmp(self)
        r.clone_into(out, "o/r")
        H.atomic_json(os.path.join(out, "code", "repos.json"), [{"full": "o/r", "branch": "main", "empty": False, "group": "other", "shared": False}])
        kw = dict(today=dt.date(2026, 12, 19), use_github=False, git_bin=GIT, progress=False)
        d1, s1, _ = HI.build_history(CFG, out, TZ, **kw)
        self.assertEqual(s1, 0)
        shutil.rmtree(R.clone_dir(out, "o/r"))
        d2, s2, msgs = HI.build_history(CFG, out, TZ, **kw)
        m1 = [x for x in d1["monthly"] if x["month"] == "2022-03"][0]
        m2 = [x for x in d2["monthly"] if x["month"] == "2022-03"][0]
        self.assertEqual((m1["commits"], m2["commits"]), (1, 1))
        self.assertEqual(s2, 3)
        self.assertEqual(d2["about"]["repositories_using_stored_rows"], ["o/r"])
        self.assertTrue(any("could not be read" in n for n in d2["about"]["notices"]))
        self.assertIn("could not be read", RH.section(d2))
        self.assertEqual(d2["about"]["repositories_without_clone"], [])

    def test_week_one_after_the_end_of_the_history_or_on_the_first_of_a_month(self):
        r = TmpRepo(self)
        r.commit({"a.py": "1\n"}, a="2026-06-03T12:00:00-06:00")
        for week1, default in (("2026-W24", "2026-W10"), ("2026-W23", "2026-W23"), ("2026-W49", "2026-W10")):  # W23 starts on June 1
            out = tmp(self)
            r.clone_into(out, "o/r")
            H.atomic_json(os.path.join(out, "code", "repos.json"), [{"full": "o/r", "branch": "main", "empty": False, "group": "other", "shared": False}])
            cfg = dict(CFG, week_numbering={"first_week": week1}, first_week_default=default, history=dict(CFG["history"], start_month="2026-01"))
            d, status, msgs = HI.build_history(cfg, out, TZ, today=dt.date(2026, 12, 19), use_github=False, git_bin=GIT, progress=False)
            self.assertEqual(status, 0, msgs)
            self.assertEqual(len(d["monthly"]), 1)
            self.assertEqual([x for x in d["weekly"] if x["week"] < week1], [])

    def test_h2_no_readable_clone_and_no_stored_rows_is_not_available_never_zero(self):
        inp = base_inputs([{"full": "o/r", "shared": False}], {"o/r": None})
        r = HI.aggregate(CFG, TZ, ["2025-01"], inp)[0][0]
        for k in ("commits", "lines_touched", "commit_days", "active_days", "est_hands_on_base_h", "est_equivalent_hours_base", "total_lines_of_code"):
            self.assertIsNone(r[k], k)
        d = {"about": {"period": {"first_month": "2025-01", "last_day": "2026-06-14"}}, "monthly": [r]}
        self.assertNotIn("0 (", RH.est2(r["est_hands_on_low_h"], r["est_hands_on_base_h"], r["est_hands_on_high_h"]))

    # ---- H3 (full run path: tests/test_usage_report.py TestRound3Weekly) and the pure part
    def test_h3_history_file_of_another_version_gives_a_one_line_message(self):
        out = tmp(self)
        H.atomic_json(HI.data_path(out), {"monthly": [{"month": "2021-11"}], "about": {}, "yearly": []})  # no schema field: an older file
        hd = HI.load_history(out)
        self.assertIn("another version", hd["_error"])
        page = RH.section(hd)
        self.assertIn("could not be shown", page)
        self.assertLess(len(page), 400)

    # ---- H4
    def test_h4_yearly_usage_answer_without_copilot_lines_never_replaces_stored_copilot_data(self):
        out = tmp(self)
        p = HF._bfile(out, "usage-2026")
        cop = {"date": "2026-03-05", "product": "copilot", "sku": "Copilot Premium Request", "quantity": 500, "grossAmount": 20}
        act = lambda n: {"date": "2026-03-05", "product": "actions", "sku": "Actions Linux", "quantity": n, "grossAmount": 1}
        mk = lambda items: H.wrap_answer("e", {}, "ok", 200, None, {"usageItems": items})
        H.store_answer(p, mk([cop, act(1000)]), HF.usage_size, HF.usage_covers)
        a = H.store_answer(p, mk([act(3000)]), HF.usage_size, HF.usage_covers)
        self.assertEqual(a, "kept")
        self.assertEqual(HF.month_from_billing(out, "2026-03")["yearly"]["requests"], 500)
        self.assertTrue(H.rejected_flags(out))
        fresh = H.store_answer(p, mk([dict(cop, quantity=520), act(10)]), HF.usage_size, HF.usage_covers)
        self.assertEqual(fresh, "replaced")  # a real update still goes through
        self.assertEqual(H.store_answer(p, mk([dict(cop, quantity=520)]), HF.usage_size, HF.usage_covers), "replaced")
        self.assertEqual(H.store_answer(p, mk([dict(cop, date="2026-04-01", quantity=900)]), HF.usage_size, HF.usage_covers), "kept")  # March lost

    def _rec(self, out, name, obs, months):
        p = os.path.join(out, name)
        os.makedirs(out, exist_ok=True)
        with open(p, "w") as f:
            json.dump({"observed": obs, "source": "by hand", "months": months}, f)
        return HF.import_recorded(out, p)

    def test_h4_two_recorded_files_with_the_same_date_both_survive(self):
        out = tmp(self)
        self._rec(out, "a.json", "2026-12-16", [{"month": "2025-07", "requests": 93}])
        self._rec(out, "b.json", "2026-12-16", [{"month": "2025-09", "requests": 500}])
        self.assertEqual(sorted(HF.recorded_by_month(out)), ["2025-07", "2025-09"])
        self.assertEqual(H.rejected_flags(out), [])

    def test_h4_a_recorded_zero_never_beats_a_recorded_non_zero(self):
        out = tmp(self)
        self._rec(out, "a.json", "2026-12-16", [{"month": "2025-07", "requests": 93}])
        self._rec(out, "b.json", "2026-12-18", [{"month": "2025-07", "requests": 0}])
        self.assertEqual(HF.recorded_by_month(out)["2025-07"]["requests"], 93)
        self._rec(out, "c.json", "2026-12-19", [{"month": "2025-07", "requests": 95}])
        self.assertEqual(HF.recorded_by_month(out)["2025-07"]["requests"], 95)  # a later non-zero figure does win

    def test_h4_bad_observed_dates_are_refused_with_a_message(self):
        out = tmp(self)
        for bad in ("12/16/2026", "2026-13-01", "yesterday", "2999-01-01"):
            with self.assertRaises(ValueError) as cm:
                self._rec(out, "x.json", bad, [{"month": "2025-07", "requests": 1}])
            self.assertTrue(str(cm.exception))
        self.assertFalse(os.path.isdir(HF.billing_paths(out)) and os.listdir(HF.billing_paths(out)))

    # ---- M1, L3
    def test_m1_a_missing_amount_is_null_not_zero(self):
        out = tmp(self)
        self._rec(out, "a.json", "2026-12-16", [{"month": "2025-07", "requests": 93}])
        rec = HF.recorded_by_month(out)["2025-07"]
        self.assertIsNone(rec["gross_usd"])
        rows, _ = HI.aggregate(CFG, TZ, ["2025-07"], base_inputs([], {}, billing={"2025-07": {"monthly_ok": False, "yearly_ok": False, "monthly": None, "yearly": None, "recorded": rec}}))
        self.assertEqual(rows[0]["copilot_premium_requests"], 93)
        self.assertIsNone(rows[0]["copilot_list_value_usd_k"])
        self.assertEqual(RH.usdk(rows[0]["copilot_list_value_usd_k"]), "not available")

    def test_l3_billing_file_that_is_a_list_or_not_json_is_refused_cleanly(self):
        import usage_report as U
        import contextlib
        import io
        out = tmp(self)
        H.atomic_json(os.path.join(out, "code", "repos.json"), [])
        for content in ("[1, 2]", "not json", "{}"):
            f = os.path.join(out, "b.json")
            with open(f, "w") as fh:
                fh.write(content)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = U.main(["--out", out, "history", "--no-github", "--billing-file", f])
            self.assertEqual(code, 2, content)
            self.assertIn("billing file could not be used", err.getvalue())
            self.assertNotIn("Traceback", err.getvalue())

    # ---- M2
    def test_m2_a_month_stored_part_way_is_fetched_again_later(self):
        out = tmp(self)
        p = HF._bfile(out, "premium-2026-12")
        H.store_answer(p, H.wrap_answer("e", {}, "ok", 200, None, {"usageItems": [{"grossQuantity": 10}]}, dt.datetime(2026, 12, 10)), HF.billing_size)
        self.assertTrue(HF.must_fetch(p, False, False, dt.date(2026, 12, 31)))
        H.store_answer(p, H.wrap_answer("e", {}, "ok", 200, None, {"usageItems": [{"grossQuantity": 40}]}, dt.datetime(2027, 1, 2)), HF.billing_size)
        self.assertTrue(HF.must_fetch(p, False, False, dt.date(2026, 12, 31)))  # inside the 3-day grace
        H.store_answer(p, H.wrap_answer("e", {}, "ok", 200, None, {"usageItems": [{"grossQuantity": 45}]}, dt.datetime(2027, 1, 5)), HF.billing_size)
        self.assertFalse(HF.must_fetch(p, False, False, dt.date(2026, 12, 31)))

    # ---- M3
    def test_m3_partial_last_month_uses_daily_data_up_to_the_last_day(self):
        days = {"2026-06-%02d" % d: {"requests": 10.0, "gross": 0.4, "net": 0.0, "by_model": {"m": 10.0}} for d in (3, 10, 20, 25, 30)}
        b = {"2026-06": {"monthly_ok": True, "yearly_ok": False, "monthly": {"requests": 50.0, "gross": 2.0, "net": 0.0, "by_model": {"m": 50.0}, "days": set(days), "daily": days},
                         "yearly": None, "recorded": None}}
        rows, _ = HI.aggregate(CFG, TZ, ["2026-06"], base_inputs([{"full": "o/r", "shared": False}], {"o/r": []}, billing=b))
        r = rows[0]
        self.assertEqual((r["period_days"], r["copilot_premium_requests"], r["copilot_days"], r["active_days"]), (14, 20.0, 2, 2))
        self.assertFalse(r["copilot_whole_month_figure"])

    def test_m3_without_daily_data_the_month_figure_is_marked_whole_month_and_days_are_capped(self):
        days = {"2026-06-%02d" % d for d in range(1, 31)}
        b = {"2026-06": {"monthly_ok": True, "yearly_ok": False, "monthly": {"requests": 100.0, "gross": 4.0, "net": 0.0, "by_model": {}, "days": days, "daily": None},
                         "yearly": None, "recorded": None}}
        r = HI.aggregate(CFG, TZ, ["2026-06"], base_inputs([{"full": "o/r", "shared": False}], {"o/r": []}, billing=b))[0][0]
        self.assertTrue(r["copilot_whole_month_figure"])
        self.assertLessEqual(r["active_days"], r["period_days"])
        self.assertEqual(r["active_days"], 14)
        self.assertIn("\u2021", RH.copilot_req(r))

    # ---- M4
    def test_m4_wal_content_is_read_and_the_source_is_unchanged(self):
        root = tmp(self)
        p = os.path.join(root, "User", "workspaceStorage", "a", "state.vscdb")
        os.makedirs(os.path.dirname(p))
        sessions = [{"sessionId": "x", "creationDate": 1_740_000_000_000, "requests": [{"requestId": "q1", "timestamp": 1_740_000_000_000, "message": {"text": "a"}}]}]
        con = sqlite3.connect(p)
        con.execute("pragma journal_mode=wal")
        con.execute("pragma wal_autocheckpoint=0")
        con.execute("create table ItemTable(key text unique, value blob)")
        con.commit()
        con.execute("pragma wal_checkpoint(truncate)")
        con.execute("insert into ItemTable values('interactive.sessions', ?)", (json.dumps(sessions),))
        con.commit()
        src = os.path.join(root, "copy")
        shutil.copytree(os.path.join(root, "User"), src)  # a copy that carries the -wal file but no live connection
        con.close()
        self.assertTrue(os.path.exists(os.path.join(src, "workspaceStorage", "a", "state.vscdb-wal")))
        before = tree_hash(src)
        st = CI.import_folder(src, "wal", tmp(self))
        self.assertEqual((st["vscdb_sessions"], st["requests"]), (1, 1))
        self.assertEqual(tree_hash(src), before)

    def test_m4_corrupt_database_is_counted_unreadable_and_exits_3(self):
        root = tmp(self)
        good = self._src(1)
        os.makedirs(os.path.join(good, "workspaceStorage", "z"))
        with open(os.path.join(good, "workspaceStorage", "z", "state.vscdb"), "wb") as f:
            f.write(b"garbage" * 1000)
        st = CI.import_folder(good, "c", tmp(self))
        self.assertEqual((st["files_unreadable"], st["partial"]), (1, True))

    def test_m4_backup_database_is_read_and_session_without_request_times_uses_the_session_time(self):
        root = tmp(self)
        p = os.path.join(root, "globalStorage", "state.vscdb.backup")
        os.makedirs(os.path.dirname(p))
        sessions = [{"sessionId": "y", "creationDate": 1_740_000_000_000, "lastMessageDate": 1_740_003_600_000,
                     "requests": [{"message": {"text": "a"}}, {"message": {"text": "b"}}, {"message": {"text": "c"}}]}]
        con = sqlite3.connect(p)
        con.execute("create table ItemTable(key text unique, value blob)")
        con.execute("insert into ItemTable values('interactive.sessions', ?)", (json.dumps(sessions),))
        con.commit()
        con.close()
        out = tmp(self)
        st = CI.import_folder(root, "b", out)
        self.assertEqual((st["requests"], st["no_time"], st["approximate_times"]), (3, 0, 3))
        rows = H.load_json(os.path.join(CI.chat_dir(out), "b.json"))["requests"]
        self.assertEqual(sorted(r["ts_ms"] for r in rows), [1_740_000_000_000, 1_740_003_600_000, 1_740_003_600_000])
        self.assertTrue(all(r["approx"] for r in rows))
        self.assertEqual(len({r["id"] for r in rows}), 3)

    # ---- M5
    def test_m5_running_time_is_not_available_and_system_requests_are_not_human_events(self):
        t = ep(2025, 3, 3, 10)
        chat = [{"id": "a", "ts_ms": int(t * 1000), "elapsed_ms": 60000, "total_elapsed_ms": 300000, "system": False},
                {"id": "b", "ts_ms": int((t + 4 * 3600) * 1000), "elapsed_ms": 1000, "total_elapsed_ms": 2000, "system": True}]
        rows, _ = HI.aggregate(CFG, TZ, ["2025-03"], base_inputs([{"full": "o/r", "shared": False}], {"o/r": []}, chat=chat))
        r = rows[0]
        self.assertIsNone(r["copilot_running_h"])
        self.assertIn("not established", r["copilot_running_h_note"])
        self.assertEqual((r["copilot_chat_requests"], r["copilot_chat_requests_system"], r["copilot_days"]), (2, 1, 1))
        self.assertAlmostEqual(r["est_hands_on_base_h"], CFG["history"]["sessions"]["lead_in_min"]["base"] / 60.0)  # the system request adds no session

    def test_m5_request_row_keeps_both_elapsed_fields_and_the_system_flag(self):
        row = CI.request_row("s", {"requestId": "r", "timestamp": 1000, "elapsedMs": 5, "result": {"timings": {"totalElapsed": 9}}, "isSystemInitiated": True})
        self.assertEqual((row["elapsed_ms"], row["total_elapsed_ms"], row["system"], row["approx"]), (5, 9, True, False))

    # ---- L1, L2
    def test_l1_a_small_weighted_request_is_a_copilot_day(self):
        out = tmp(self)
        bd = HF.billing_paths(out)
        H.atomic_json(os.path.join(bd, "premium-2025-07.json"), H.wrap_answer("e", {}, "ok", 200, None, {"usageItems": [{"grossQuantity": 0.33, "model": "m"}]}))
        H.atomic_json(os.path.join(bd, "premium-2025-07-05.json"), H.wrap_answer("e", {}, "ok", 200, None, {"usageItems": [{"grossQuantity": 0.33, "model": "m"}]}))
        self.assertEqual(sorted(HF.month_from_billing(out, "2025-07")["monthly"]["days"]), ["2025-07-05"])
        gh = FakeGh({"year=2025&month=7": {"usageItems": [{"grossQuantity": 0.33, "model": "m"}]}})
        HF.fetch_billing(CFG, tmp(self), "gh", "<login>", dt.date(2025, 7, 20), runner=gh)
        self.assertTrue(any("&day=" in c for c in gh.calls))  # a month under one request still gets its daily fetch

    def test_l2_the_unauthenticated_rate_limit_text_is_a_rate_limit_not_a_missing_scope(self):
        msg = "gh: API rate limit exceeded for 1.2.3.4. (But here's the good news: Authenticated requests get a higher rate limit.) (HTTP 403)"
        self.assertEqual(H.categorize_rest(403, msg), "rate limit")
        self.assertEqual(H.categorize_rest(404, 'This API operation needs the "user" scope. (HTTP 404)'), "auth")

    # ---- P1-P4
    def _hd(self, outside=None):
        t = ep(2025, 3, 3, 10)
        rows, _ = HI.aggregate(CFG, TZ, ["2025-03", "2025-04"], base_inputs([{"full": "o/r", "shared": False}], {"o/r": [crow("a1", t, touched=6100, code=6100)]}))
        for r in rows:
            r["contributions_outside_scope"] = outside
        hd = {"schema": HI.SCHEMA_VERSION, "monthly": rows, "yearly": HI.yearly_rows(rows),
              "about": {"period": {"first_month": "2025-03", "last_day": "2026-06-14"}, "notices": [], "recorded_billing_months": [], "estimate_settings": {
                  "sessions_gap_min": CFG["history"]["sessions"]["gap_min"], "sessions_lead_in_min": CFG["history"]["sessions"]["lead_in_min"],
                  "bulk_commit_added_lines": 5000}, "bot_authors": {"configured": [{"label": "Lovable", "names": ["x"]}]}, "first_month_with_billing_data": None,
                  "stock_duplicate_effect": {}, "placeholder_commits": 0}}
        return hd

    def test_p1_p2_tables_are_split_short_and_estimates_have_two_significant_digits(self):
        page = RH.section(self._hd())
        self.assertIn("<h4>Measured</h4>", page)
        self.assertIn("Estimates: base figure, then low to high", page)
        self.assertEqual(page.count("<table"), 4)
        for tbl in re.findall(r"<table.*?</table>", page, re.S):
            self.assertLessEqual(len(re.findall(r"<th", tbl)), 11)
        self.assertNotIn("nowrap", page)
        self.assertEqual(RH.est2(3100.4, 6137.0, 12999.0), "6,100 (3,100 to 13,000)")
        self.assertEqual(RH.est2(4.84, 12.3, 23.1), "12 (4.8 to 23)")
        self.assertEqual(RH.cost2(300.0, 740.4, 1500.0), "$740k (300 to 1,500)")

    def test_p3_limits_are_short_and_use_plain_words(self):
        page = RH.section(self._hd())
        lim = page.split("Limits of the history")[1]
        self.assertLessEqual(lim.count("<li>"), 8)
        for field in ("commits_ai_builder_bots", "lines_touched", "est_", "landed view", "ai_builder"):
            self.assertNotIn(field, lim)
        self.assertIn("Lovable", lim)
        self.assertIn("Lines landed", lim)

    def test_p4_outside_scope_column_only_when_a_month_has_a_value(self):
        self.assertNotIn("outside scope", RH.section(self._hd(None)))
        self.assertIn("outside scope", RH.section(self._hd(7)))
