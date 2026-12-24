import copy
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import code_metrics as CM  # noqa: E402
import github as G  # noqa: E402
import metrics as M  # noqa: E402
import render  # noqa: E402
import repos as R  # noqa: E402
import usage_report as U  # noqa: E402
import weeks as W  # noqa: E402
from tests.test_code_metrics import CFG, GIT, TZ, Repo, week  # noqa: E402

LABEL = "2026-W50"


def tmpdir(test):
    d = tempfile.mkdtemp()
    test.addCleanup(lambda: shutil.rmtree(d, ignore_errors=True))
    return d


def row(name, touched, loc, shared=False, **kw):
    r = {"repo": "o/" + name, "group": "other", "shared": shared, "basis": "owner" if shared else "all", "git_status": "fresh",
         "issues_status": "fresh", "git_as_of": "2026-12-16", "issues_as_of": "2026-12-16",
         "lines": {s: CM.lines_row(touched, 0, 0) for s in ("owner", "all")}, "loc_start": loc - touched, "loc_end": loc,
         "loc_by_class": {"code": loc, "test": 0, "config": 0}, "residual": 0,
         "issues_created": {"owner": 1, "all": 1}, "issues_closed": {"owner": 1, "all": 1}}
    r.update(kw)
    return r


def broken(name):
    return row(name, 0, 0, git_status="missing", issues_status="missing", lines=None, loc_start=None, loc_end=None, loc_by_class=None,
               residual=None, issues_created=None, issues_closed=None)


def fake_gh(test, body):
    p = os.path.join(tmpdir(test), "gh")
    with open(p, "w") as f:
        f.write("#!/bin/sh\n" + body)
    os.chmod(p, 0o755)
    return p


class TestPartialTotals(unittest.TestCase):
    def test_total_is_not_available_when_a_repo_is_unreadable(self):
        t = CM.totals([row("a", 10, 100), broken("b")])
        for k in ("issues_created", "issues_closed", "lines_touched", "lines_deleted", "loc_total", "loc_change"):
            self.assertIsNone(t[k], k)
        self.assertTrue(t["partial"])
        ok = CM.totals([row("a", 10, 100), row("b", 5, 50)])
        self.assertEqual((ok["lines_touched"], ok["loc_total"], ok["loc_by_class"]["code"]), (15, 150, 150))

    def test_page_and_trend_do_not_show_a_lower_number(self):
        good = week("2026-W49", 1.0, 1000)
        bad = week(LABEL, 1.0, 600)
        blk = {"repos": [row("a", 10, 100), broken("b")], "warnings": []}
        blk["totals"] = CM.totals(blk["repos"])
        bad["code"] = blk
        tr = M.trend({"2026-W49": good, LABEL: bad}, LABEL)
        r = {x["name"]: x for x in tr["rows"]}["Total lines of code"]
        self.assertIsNone(r["values"][-1])
        self.assertIsNone(r["vs_previous"])
        self.assertEqual(r["all_time"], 1000)  # the latest week that has data
        self.assertEqual(r["avg_last4_weeks"], 1)
        eff, effv = M.code_effects(blk, 2.0, 1000.0)
        self.assertIsNone(effv["lines_touched"])
        self.assertIsNone(eff["lines_touched_per_hands_on_hour"])
        self.assertIsNone(eff["list_price_per_1000_lines_touched"])
        html = "".join(render.code_section(blk))
        self.assertIn("Total (partial)", html)
        self.assertIn("not available", html)
        self.assertNotIn(">10<", html.split("Total (partial)")[1][:40])


class TestStoredKept(unittest.TestCase):
    def test_failed_repo_keeps_stored_row_marked_stale_with_date(self):
        old = {"repos": [row("a", 10, 100, git_as_of="2026-12-10", issues_as_of="2026-12-10")], "as_of": "2026-12-14"}
        res = {"repo": {"full": "o/a", "group": "other", "shared": False}, "git_status": "missing", "issues_status": "missing",
               "git_as_of": None, "issues_as_of": None,
               "weeks": {LABEL: {"lines": None, "loc_start": None, "loc_end": None, "loc_by_class": None, "residual": None,
                                 "issues_created": None, "issues_closed": None}}}
        rows = CM.build_rows([res], [LABEL], {LABEL: old})[LABEL]
        self.assertEqual(rows[0]["git_status"], "stale")
        self.assertEqual(rows[0]["loc_end"], 100)
        self.assertEqual(rows[0]["git_as_of"], "2026-12-10")
        t = CM.totals(rows)
        self.assertEqual((t["lines_touched"], t["issues_created"], t["stale_repos"]), (10, 1, ["o/a"]))
        self.assertIn("stored copy from 2026-12-10", " ".join(CM.warnings_for(rows, t)))


class TestRepair(unittest.TestCase):
    def test_repair_fills_absent_and_partial_weeks_without_transcripts(self):
        out = tmpdir(self)
        w = M.compute_week(LABEL, {"usage": [], "tools": [], "results": [], "humans": [], "gaps": []}, CFG, TZ, None, None)
        w2 = copy.deepcopy(w)
        w2["week"] = "2026-W49"
        w2["code"] = {"repos": [], "totals": {"partial": True, "issues_created": None, "loc_total": None, "stale_repos": []}, "warnings": []}
        U.save_json(U.week_path(out, LABEL), w)
        U.save_json(U.week_path(out, "2026-W49"), w2)
        self.assertTrue(CM.needs_repair(w) and CM.needs_repair(w2))
        good = {"repos": [row("a", 10, 100)], "warnings": []}
        good["totals"] = CM.totals(good["repos"])
        calls = []

        def fake(cfg, out_, labels, tz, **kw):
            calls.append(list(labels))
            return {l: copy.deepcopy(good) for l in labels}, False
        orig = CM.gather
        CM.gather = fake
        try:
            done, rc = U.repair_weeks(CFG, out)
        finally:
            CM.gather = orig
        self.assertEqual(sorted(done), ["2026-W49", LABEL])
        self.assertEqual(calls, [["2026-W49", LABEL]])  # one pass for all weeks
        self.assertEqual(rc, 0)
        st = U.load_weeks(out)
        self.assertFalse(CM.needs_repair(st[LABEL]))
        self.assertEqual(st[LABEL]["effectiveness"]["lines_touched"], 10)
        self.assertTrue(os.path.exists(U.report_path(out, LABEL)))
        self.assertTrue(os.path.exists(os.path.join(out, "usage-data.json")))


class TestGitHubDown(unittest.TestCase):
    def make_out(self, test):
        out = tmpdir(test)
        r = Repo(test)
        r.write("a.py", "1\n2\n3\n")
        r.commit("c", when="2026-12-08T12:00:00-06:00")
        os.makedirs(os.path.join(out, "repos"))
        subprocess.run([GIT, "clone", "-q", "--bare", r.dir, R.clone_dir(out, "o/r")], check=True, capture_output=True)
        U.save_json(os.path.join(out, "code", "repos.json"), [{"full": "o/r", "branch": "main", "empty": False, "group": "other", "shared": False}])
        U.save_json(os.path.join(out, "issues", "o__r.json"), {"updated_max": None, "issues": {}, "fetched": "2026-12-10"})
        return out

    def test_gh_failing_uses_stored_clones_and_marks_stale(self):
        out = self.make_out(self)
        gh = fake_gh(self, "echo 'could not resolve host' >&2\nexit 1\n")
        cfg = copy.deepcopy(CFG)
        cfg["code_repos"]["owner"] = "o"
        cfg["code_repos"]["extra"] = []
        blocks, degraded = CM.gather(cfg, out, [LABEL], TZ, progress=False, gh_bin=gh, git_bin=GIT)
        self.assertTrue(degraded)
        b = blocks[LABEL]
        self.assertEqual(b["repos"][0]["git_status"], "stale")
        self.assertEqual(b["repos"][0]["lines"]["all"]["touched"], 3)
        self.assertEqual(b["totals"]["lines_touched"], 3)
        self.assertEqual(b["totals"]["stale_repos"], ["o/r"])
        self.assertTrue(any("could not" in w.lower() for w in b["warnings"]))

    def test_one_extra_repo_failing_does_not_stop_discovery_and_vanished_repo_stays(self):
        out = self.make_out(self)
        U.save_json(os.path.join(out, "code", "repos.json"), [
            {"full": "o/r", "branch": "main", "empty": False, "group": "other", "shared": False},
            {"full": "o/gone", "branch": "main", "empty": False, "group": "other", "shared": False},
            {"full": "x/extra", "branch": "main", "empty": False, "group": "other", "shared": True}])
        gh = fake_gh(self, '''case "$*" in
 *"repo list"*) echo '[{"name":"r","isEmpty":false,"isFork":false,"defaultBranchRef":{"name":"main"}},{"name":"NEWONE","isEmpty":true,"isFork":false,"defaultBranchRef":null}]';;
 *"repo view"*) echo 'Could not resolve to a Repository' >&2; exit 1;;
 *) echo me;; esac
''')
        cfg = copy.deepcopy(CFG)
        cfg["code_repos"]["owner"] = "o"
        cfg["code_repos"]["extra"] = ["x/extra"]
        lst, notes, down = CM.discover(cfg, gh, out)
        names = {r["full"]: r for r in lst}
        self.assertIn("o/NEWONE", names)  # the failing extra repository does not hide new ones
        self.assertTrue(names["x/extra"]["gone"])
        self.assertTrue(names["o/gone"]["gone"])  # disappeared: stays with last known data
        self.assertFalse(down)
        text = " ".join(notes)
        self.assertIn("extra", text)
        self.assertIn("gone", text)
        cfg["code_repos"]["exclude"] = ["o/gone"]
        lst, _, _ = CM.discover(cfg, gh, out)
        self.assertNotIn("o/gone", [r["full"] for r in lst])


class TestRunLockAndClone(unittest.TestCase):
    def test_second_run_is_refused(self):
        out = tmpdir(self)
        a = U.acquire_lock(out)
        self.assertIsNotNone(a)
        self.assertIsNone(U.acquire_lock(out))
        rc = U.main(["--out", out, "render", "--week", LABEL])
        self.assertEqual(rc, U.EXIT_REFUSED)
        a.close()
        self.assertIsNotNone(U.acquire_lock(out))

    def test_failed_clone_never_deletes_a_folder_it_did_not_create(self):
        out = tmpdir(self)
        d = R.clone_dir(out, "o/r")

        def other_run_wins(cmd, timeout):
            os.makedirs(os.path.join(d, "refs"))  # another run finished its clone meanwhile
            open(os.path.join(d, "HEAD"), "w").write("x")
            os.makedirs(cmd[-1])
            return subprocess.CompletedProcess(cmd, 1, b"", b"fatal")
        self.assertEqual(R.refresh_clone(GIT, "gh", "o/r", "main", out, runner=other_run_wins), "missing")
        self.assertTrue(os.path.isdir(os.path.join(d, "refs")))
        self.assertEqual([x for x in os.listdir(os.path.dirname(d)) if ".tmp-" in x], [])

    def test_clone_goes_to_temp_name_then_rename(self):
        out = tmpdir(self)
        seen = []

        def ok(cmd, timeout):
            seen.append(cmd[-1])
            os.makedirs(os.path.join(cmd[-1], "refs"))
            open(os.path.join(cmd[-1], "HEAD"), "w").write("x")
            return subprocess.CompletedProcess(cmd, 0, b"", b"")
        self.assertEqual(R.refresh_clone(GIT, "gh", "o/r", "main", out, runner=ok), "fresh")
        self.assertIn(".tmp-", seen[0])
        self.assertTrue(R.clone_usable(R.clone_dir(out, "o/r")))

    def test_leftover_git_locks_and_damaged_clone_are_cleared(self):
        out = tmpdir(self)
        d = R.clone_dir(out, "o/r")
        os.makedirs(os.path.join(d, "refs", "heads"))
        open(os.path.join(d, "HEAD"), "w").write("x")
        lock = os.path.join(d, "refs", "heads", "main.lock")
        open(lock, "w").write("")

        def ok(cmd, timeout):
            self.assertFalse(os.path.exists(lock))
            return subprocess.CompletedProcess(cmd, 0, b"", b"")
        self.assertEqual(R.refresh_clone(GIT, "gh", "o/r", "main", out, runner=ok), "fresh")
        shutil.rmtree(os.path.join(d, "refs"))  # damaged: no refs
        calls = []

        def clone(cmd, timeout):
            calls.append(cmd[len(cmd) - 4 + 0] if False else "clone" if "clone" in cmd else "fetch")
            if "clone" in cmd:
                os.makedirs(os.path.join(cmd[-1], "refs"))
                open(os.path.join(cmd[-1], "HEAD"), "w").write("x")
            return subprocess.CompletedProcess(cmd, 0, b"", b"")
        self.assertEqual(R.refresh_clone(GIT, "gh", "o/r", "main", out, runner=clone), "fresh")
        self.assertEqual(calls, ["clone"])


class TestCacheKeyAndRobustness(unittest.TestCase):
    def test_key_changes_with_owner_regex_and_time_zone(self):
        a = R.class_key(CFG, TZ)
        c2 = copy.deepcopy(CFG)
        c2["code_repos"]["owner_author_regex"] = "someone else"
        self.assertNotEqual(a, R.class_key(c2, TZ))
        self.assertNotEqual(a, R.class_key(CFG, ZoneInfo("UTC")))
        c3 = copy.deepcopy(CFG)
        c3["file_classes"]["code_suffixes"].append(".zzz")
        self.assertNotEqual(a, R.class_key(c3, TZ))

    def test_null_state_file_recovers(self):
        out = tmpdir(self)
        os.makedirs(os.path.join(out, "code"))
        open(R.state_path(out, "o/r"), "w").write("null")
        self.assertEqual(R.load_state(out, "o/r", CFG, TZ)["head"], None)

    def test_symlink_replacing_a_file(self):
        r = Repo(self)
        r.write("a.py", "1\n2\n3\n")
        r.write("b.py", "x\n")
        r.write("c.py", "y\n")
        r.commit(when="2026-12-02T12:00:00-06:00")
        os.remove(os.path.join(r.dir, "a.py"))
        os.symlink("b.py", os.path.join(r.dir, "a.py"))
        r.write("b.py", "x\n2\n3\n4\n5\n")
        r.write("c.py", "y\nz\n")
        r.commit("type change plus edits", when="2026-12-08T12:00:00-06:00")
        git = r.git()
        head = git.run(["rev-parse", "HEAD"]).decode().strip()
        st, _ = R.update_history(git, R.new_state(CFG, TZ), head, CFG, TZ)
        w = R.week_rows(git, st, [LABEL], TZ, CFG)[LABEL]
        self.assertEqual(w["lines"]["all"], [5, 0, 3])  # b.py +4, c.py +1, a.py's 3 lines removed
        self.assertEqual(w["residual"], 0)

    def test_loc_split_by_class(self):
        r = Repo(self)
        r.write("a.py", "1\n2\n")
        r.write("tests/test_a.py", "1\n")
        r.write("ci.yaml", "k: v\nj: w\n3: 4\n")
        r.write("notes.md", "doc\n")
        r.commit()
        git = r.git()
        head = git.run(["rev-parse", "HEAD"]).decode().strip()
        st, _ = R.update_history(git, R.new_state(CFG, TZ), head, CFG, TZ)
        self.assertEqual(R.loc_at(git, st, head, R.make_class_of(CFG)), [2, 1, 3])


class TestTrendCoverage(unittest.TestCase):
    def test_calendar_average_names_short_coverage_and_gaps_show(self):
        ws = {l: week(l, float(i), 100 * i) for i, l in ((46, "2026-W46"), (47, "2026-W47"), (50, "2026-W50"))}
        tr = M.trend(ws, "2026-W50")
        self.assertEqual(tr["weeks"][-4:], ["2026-W47", "2026-W48", "2026-W49", "2026-W50"])
        r = {x["name"]: x for x in tr["rows"]}["Hands-on hours"]
        self.assertEqual(r["avg_last4_weeks"], 2)
        self.assertEqual(r["avg_last4"], (47 + 50) / 2.0)  # calendar weeks that exist, not the last four stored weeks
        self.assertIsNone(r["vs_previous"])  # W49 is absent
        note = render.trend_notes(tr, {"imports": {"text": "Imports count.", "as_of": "2026-12-16"}})
        self.assertIn("covers fewer than 4 weeks", note)
        self.assertIn("Hands-on hours (2 of 4 weeks)", note)
        self.assertIn("Imports count.", note)


if __name__ == "__main__":
    unittest.main()
