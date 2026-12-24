import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import code_metrics as CM  # noqa: E402
import export as X  # noqa: E402
import issues as I  # noqa: E402
import metrics as M  # noqa: E402
import render  # noqa: E402
import repos as R  # noqa: E402
import weeks as W  # noqa: E402

from tests.fixture_config import CFG  # noqa: E402
TZ = ZoneInfo(CFG["timezone"])
GIT = R.resolve_git(CFG)


class Repo:
    """A real temporary git repository with controllable author and committer date."""

    def __init__(self, test):
        self.dir = tempfile.mkdtemp()
        test.addCleanup(lambda: shutil.rmtree(self.dir, ignore_errors=True))
        self.n = 0
        self.g("init", "-q", "-b", "main")

    def g(self, *args, author="octo-dev", when="2026-12-08T12:00:00-06:00"):
        env = dict(os.environ, GIT_AUTHOR_NAME=author, GIT_AUTHOR_EMAIL="a" "@x.invalid", GIT_COMMITTER_NAME=author,
                   GIT_COMMITTER_EMAIL="a" "@x.invalid", GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
        p = subprocess.run([GIT, "-C", self.dir] + list(args), capture_output=True, env=env, text=True)
        assert p.returncode == 0, p.stderr
        return p.stdout

    def write(self, path, text):
        p = os.path.join(self.dir, path)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)

    def commit(self, msg="c", **kw):
        self.g("add", "-A")
        self.g("commit", "-q", "-m", msg, **kw)
        return self.g("rev-parse", "HEAD").strip()

    def rows(self, rev="HEAD"):
        git = R.Git(GIT, os.path.join(self.dir, ".git"))
        b = R.BlobCounter(git, {})
        try:
            return R.scan(git, rev, CFG, R.make_is_code(CFG), b)
        finally:
            b.close()

    def git(self):
        return R.Git(GIT, os.path.join(self.dir, ".git"))


class TestHunks(unittest.TestCase):
    def test_hunk_accounting_and_blank_lines(self):
        r = Repo(self)
        r.write("a.py", "a\nb\n\nc\n")
        r.commit("one")
        r.write("a.py", "a\nB\n   \nc\nd\n\n")  # b->B modified, blank lines ignored, d added
        r.commit("two")
        rows = {x[0]: x for x in r.rows()}
        two = [x for x in r.rows() if x[3:] == (1, 1, 1)]
        self.assertEqual(len(two), 1)
        one = [x for x in r.rows() if x[3:] == (3, 0, 0)]
        self.assertEqual(len(one), 1)

    def test_pure_deletion_and_replacement_sizes(self):
        r = Repo(self)
        r.write("a.go", "1\n2\n3\n4\n5\n")
        r.commit()
        r.write("a.go", "1\nX\nY\n5\n")  # 3 lines replaced by 2: modified 2, deleted 1
        r.commit()
        last = r.rows()[0]
        self.assertEqual(last[3:], (0, 2, 3))
        self.assertEqual(last[5] - last[4], 1)  # deleted = gross_removed - modified

    def test_non_code_ignored(self):
        r = Repo(self)
        r.write("README.md", "x\ny\n")
        r.write("data/x.py", "a\n")
        r.write("b.json", "{}\n")
        r.commit()
        self.assertEqual([x[3:] for x in r.rows() if x[3:] != (0, 0, 0)], [])

    def test_rename_is_not_a_change_and_edit_counts(self):
        r = Repo(self)
        r.write("old.py", "a\nb\nc\nd\n")
        r.commit()
        r.g("mv", "old.py", "new.py")
        r.commit("rename")
        self.assertEqual(r.rows()[0][3:], (0, 0, 0))
        r.write("new.py", "a\nb\nc\nd\ne\n")
        r.commit("edit")
        self.assertEqual(r.rows()[0][3:], (1, 0, 0))

    def test_rename_across_class_is_whole_file(self):
        r = Repo(self)
        r.write("tool.py", "a\nb\n\nc\n")
        r.commit()
        r.g("mv", "tool.py", "tool.md")
        r.commit("to docs")
        self.assertEqual(r.rows()[0][3:], (0, 0, 3))
        os.makedirs(os.path.join(r.dir, "src"))
        r.g("mv", "tool.md", "src/tool.py")
        r.commit("back")
        self.assertEqual(r.rows()[0][3:], (3, 0, 0))

    def test_merge_commit_first_parent(self):
        r = Repo(self)
        r.write("a.py", "1\n")
        r.commit()
        r.g("checkout", "-q", "-b", "feat")
        r.write("f.py", "x\ny\nz\n")
        r.commit("feature work")
        r.g("checkout", "-q", "main")
        r.write("a.py", "1\n2\n")
        r.commit("main work")
        r.g("merge", "--no-ff", "-q", "-m", "merge feat", "feat")
        rows = r.rows()
        self.assertEqual(len(rows), 3)  # root, main work, merge (feature commit itself is not on the first-parent chain)
        self.assertEqual(rows[0][3:], (3, 0, 0))  # the merge brings in 3 lines against its first parent, once
        self.assertEqual(sum(x[3] + x[4] for x in rows), 1 + 1 + 3)


class TestHistory(unittest.TestCase):
    def build(self):
        r = Repo(self)
        r.write("a.py", "a\nb\nc\n")
        r.commit("w49", when="2026-12-02T12:00:00-06:00")
        r.write("a.py", "a\nb\nc\nd\ne\n")
        r.write("b.py", "x\n")
        r.commit("w50 mon", author="Someone Else", when="2026-12-07T00:00:00-06:00")
        r.write("a.py", "a\nQ\nc\nd\ne\n")
        r.commit("w50 sun late", when="2026-12-13T23:59:59-06:00")
        r.write("a.py", "a\nQ\nc\n")
        r.commit("w51 mon", when="2026-12-14T00:00:00-06:00")
        return r

    def state(self, r):
        git = r.git()
        head = git.run(["rev-parse", "HEAD"]).decode().strip()
        st, _ = R.update_history(git, R.new_state(CFG, TZ), head, CFG, TZ)
        return git, st

    def test_week_boundaries_in_time_zone_and_stock_check(self):
        r = self.build()
        git, st = self.state(r)
        rows = R.week_rows(git, st, ["2026-W49", "2026-W50", "2026-W51"], TZ, CFG)
        w50 = rows["2026-W50"]
        self.assertEqual(w50["lines"]["all"], [3, 1, 1])  # Mon 00:00 commit and Sun 23:59:59 commit are in W50, W51 Mon is not
        self.assertEqual(w50["loc_start"], 3)
        self.assertEqual(w50["loc_end"], 6)
        for l, v in rows.items():
            self.assertEqual(v["residual"], 0, l)
        self.assertEqual(rows["2026-W51"]["loc_end"], 4)
        self.assertEqual(rows["2026-W49"]["loc_start"], 0)  # before the repo existed

    def test_shared_repo_author_filter(self):
        r = self.build()
        git, st = self.state(r)
        w50 = R.week_rows(git, st, ["2026-W50"], TZ, CFG)["2026-W50"]["lines"]
        self.assertEqual(w50["all"], [3, 1, 1])
        self.assertEqual(w50["owner"], [0, 1, 1])  # the Monday commit by someone else is not the owner's
        rows = [{"repo": "o/r", "group": "other", "shared": True, "basis": "owner", "git_status": "fresh", "issues_status": "fresh",
                 "lines": {s: CM.lines_row(*w50[s]) for s in ("owner", "all")}, "loc_start": 3, "loc_end": 6, "residual": 0,
                 "issues_created": {"owner": 1, "all": 5}, "issues_closed": {"owner": 0, "all": 2}}]
        t = CM.totals(rows)
        self.assertEqual((t["lines_touched"], t["lines_deleted"], t["loc_total"], t["issues_created"]), (1, 0, 6, 1))

    def test_incremental_update_equals_full(self):
        r = self.build()
        git = r.git()
        first = git.run(["rev-parse", "HEAD~2"]).decode().strip()
        st, _ = R.update_history(git, R.new_state(CFG, TZ), first, CFG, TZ)
        head = git.run(["rev-parse", "HEAD"]).decode().strip()
        st, changed = R.update_history(git, st, head, CFG, TZ)
        _, full = self.state(r)
        self.assertTrue(changed)
        self.assertEqual(st["days"], full["days"])

    def test_failed_fetch_is_stale_or_missing_never_zero(self):
        out = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(out, ignore_errors=True))
        fail = lambda cmd, timeout: subprocess.CompletedProcess(cmd, 1, b"", b"fatal")
        self.assertEqual(R.refresh_clone(GIT, "gh", "o/r", "main", out, runner=fail), "missing")
        os.makedirs(os.path.join(R.clone_dir(out, "o/r"), "refs"))
        open(os.path.join(R.clone_dir(out, "o/r"), "HEAD"), "w").write("ref: refs/heads/main\n")
        self.assertEqual(R.refresh_clone(GIT, "gh", "o/r", "main", out, runner=fail), "stale")
        rows = [{"repo": "o/a", "group": "other", "shared": False, "basis": "all", "git_status": "missing", "issues_status": "missing",
                 "lines": None, "loc_start": None, "loc_end": None, "residual": None, "issues_created": None, "issues_closed": None},
                {"repo": "o/b", "group": "other", "shared": False, "basis": "all", "git_status": "fresh", "issues_status": "fresh",
                 "lines": {"owner": CM.lines_row(2, 0, 0), "all": CM.lines_row(2, 0, 0)}, "loc_start": 0, "loc_end": 2, "residual": 0,
                 "issues_created": {"owner": 1, "all": 1}, "issues_closed": {"owner": 0, "all": 0}}]
        t = CM.totals(rows)
        self.assertTrue(t["partial"])
        self.assertEqual(t["lines_unavailable"], ["o/a"])
        self.assertEqual(CM.totals(rows[:1])["lines_touched"], None)  # nothing readable: not available, not 0

    def test_prefilter_agrees_with_classifier(self):
        r = Repo(self)
        for p in ("a.py", "docs/x.md", "node_modules/p/i.js", "src/data/z.py", "x/foo-evidence/q.py", "pkg/package-lock.json", "w.min.js", "t/test_a.py"):
            r.write(p, "1\n2\n")
        r.commit()
        self.assertEqual(r.rows()[0][3:], (4, 0, 0))  # a.py and t/test_a.py only... plus none else
        git = r.git()
        head = git.run(["rev-parse", "HEAD"]).decode().strip()
        st, _ = R.update_history(git, R.new_state(CFG, TZ), head, CFG, TZ)
        self.assertEqual(sum(R.loc_at(git, st, head, R.make_class_of(CFG))), 4)


class TestIssues(unittest.TestCase):
    def test_counts_by_week_and_owner(self):
        cache = {"issues": {"1": ["2026-12-08T10:00:00Z", "2026-12-09T10:00:00Z", True, True],
                            "2: ".strip(): ["2026-12-08T10:00:00Z", None, False, False],
                            "3": ["2026-12-01T10:00:00Z", "2026-12-08T10:00:00Z", True, False]}}
        c = I.week_counts(cache, ["2026-W49", "2026-W50"], TZ)
        self.assertEqual(c["2026-W50"]["created"], {"owner": 1, "all": 2})
        self.assertEqual(c["2026-W50"]["closed"], {"owner": 1, "all": 2})
        self.assertEqual(c["2026-W49"]["created"]["all"], 1)

    def test_incremental_fetch_uses_since_and_stores_no_text(self):
        calls = []

        def gql(q, v):
            calls.append(v)
            return {"repository": {"issues": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [
                {"number": 5, "createdAt": "2026-12-08T10:00:00Z", "closedAt": "2026-12-09T10:00:00Z", "updatedAt": "2026-12-09T10:00:00Z",
                 "author": {"login": "Me"}, "timelineItems": {"nodes": [{"actor": {"login": "someone"}}]}}]}}}
        c = I.fetch("o/r", "me", {"updated_max": "2026-12-01T00:00:00Z", "issues": {}}, gql)
        self.assertEqual(calls[0]["since"], "2026-12-01T00:00:00Z")
        self.assertEqual(c["issues"]["5"][2:], [True, False])
        self.assertNotIn("someone", json.dumps(c).lower())


class TestMoney(unittest.TestCase):
    def test_usd_k(self):
        for v, s in ((450000, "$450k"), (1089018, "$1,089k"), (1834.8, "$1.83k"), (127.94, "$0.128k"), (8.99, "$0.00899k"), (0, "$0k")):
            self.assertEqual(render.usd_k(v), s)
        self.assertEqual(render.usd_k(None), "not available")

    def test_no_raw_usd_on_page(self):
        data = {"usage": [(10, 1.0, "sonnet-5-5", 100000, 0, 0, 0, 0, False, "p")], "tools": [], "results": [],
                "humans": [(1.0, "prompt", 100, 0, "p")], "gaps": [(1.0, 60.0, 0, "sonnet-5-5", False, "p")]}
        label = "2026-W50"
        a, _ = W.week_bounds(label, TZ)
        data["usage"][0] = (10, a + 100, "sonnet-5-5", 100000, 0, 0, 0, 0, False, "p")
        data["humans"] = [(a + 100, "prompt", 100, 0, "p")]
        data["gaps"] = [(a + 100, a + 160, 0, "sonnet-5-5", False, "p")]
        rates = {k: {"p25": 50.0, "p50": 100.0, "p75": 150.0, "count": 1, "title": k} for k in CFG["labor"]}
        gh = {"prs": [{"number": 1, "title": "t", "repo": "o/r", "createdAt": None, "mergedAt": None, "additions": 5, "deletions": 1,
                       "files": [{"path": "a.py", "additions": 5, "deletions": 1}]}], "created": 1, "closed_unmerged": 0}
        code = {"repos": [], "totals": {"issues_created": 1, "issues_closed": 1, "lines_touched": 10, "lines_deleted": 1, "loc_total": 20,
                                        "loc_change": 9, "partial": False, "residual_repos": []}, "warnings": []}
        w = M.compute_week(label, data, CFG, TZ, rates, gh, code)
        w["generated"] = "now"
        page = render.render_week(w, M.trend({label: w}, label))
        n = 0
        for m in re.finditer(r"\$[\d,]+(?:\.\d+)?", page):
            n += 1
            self.assertEqual(page[m.end()], "k", page[m.start() - 20:m.end() + 5])
        self.assertGreater(n, 5)
        self.assertIn("USD in thousands ($k)", page)


def week(label, hours, loc, issues=1):
    return {"week": label, "hands_on": {"base": hours}, "cycle": {"total_h": 1}, "equivalent": {"partial": True},
            "usage": {"list_price_cost": 1000.0}, "effectiveness": {"merged_prs": 1, "prompts": 1},
            "code": {"totals": {"issues_created": issues, "issues_closed": 0, "lines_touched": 5, "lines_deleted": 1, "loc_total": loc}}}


class TestTrend(unittest.TestCase):
    def setUp(self):
        self.weeks = {"2026-W%02d" % i: week("2026-W%02d" % i, float(i), 100 * i) for i in range(41, 51)}

    def test_column_order_on_page(self):
        w = self.weeks["2026-W50"]
        tr = M.trend(self.weeks, "2026-W50")
        t = render.render_week(dict(M.compute_week("2026-W50", {"usage": [], "tools": [], "results": [], "humans": [], "gaps": []}, CFG, TZ, None, None), generated="x"), tr, first_week="2021-W44")
        i = [t.index(x) for x in ("<th>All time</th>", "<th>Average, last 4 weeks</th>", '<th class="m">Measure</th>', "<th>Wk 260<small>", "<th>Shape</th>",
                                  "<th>vs last week</th>", "<th>vs prior 4-week average</th>")]
        self.assertEqual(i, sorted(i))

    def test_all_time_sums_flows_and_not_stocks(self):
        tr = M.trend(self.weeks, "2026-W50")
        rows = {r["name"]: r for r in tr["rows"]}
        self.assertEqual(rows["Hands-on hours"]["all_time"], sum(range(41, 51)))
        self.assertEqual(rows["Hands-on hours"]["avg_last4"], (47 + 48 + 49 + 50) / 4.0)
        self.assertEqual(rows["Total lines of code"]["all_time"], 5000)  # latest, not a sum
        self.assertEqual(rows["Issues created"]["all_time"], 10)

    def test_ratio_is_pooled_not_averaged(self):
        spec = {"name": "r", "kind": "ratio", "unit": "n", "fn": None, "num": lambda w: w["n"], "den": lambda w: w["d"]}
        ws = {"2026-W49": {"n": 1, "d": 1}, "2026-W50": {"n": 1, "d": 9}}
        r = M.trend(ws, "2026-W50", fields=[spec])["rows"][0]
        self.assertAlmostEqual(r["all_time"], 0.2)  # pooled 2/10, an average of ratios would be 0.555
        self.assertAlmostEqual(r["avg_last4"], 0.2)


class TestExport(unittest.TestCase):
    def test_weekly_equals_sum_of_daily_rows(self):
        label = "2026-W50"
        a, _ = W.week_bounds(label, TZ)
        usage = [(10 + i, a + 3600 * i * 7, "sonnet-5-5" if i % 2 else "opus-5-5", 100, 50, 10, 5, 0, False, "p%d" % (i % 3)) for i in range(40)]
        gaps = [(a + 4000 * i, a + 4000 * i + 300, i % 2, "sonnet-5-5", False, "p%d" % (i % 3)) for i in range(30)] + [(a + 99, a + 5000, 2, None, False, "p0")]
        humans = [(a + 5000 * i + 2000, "prompt" if i % 2 else "command", 300, 50, "p%d" % (i % 3)) for i in range(25)]
        data = {"usage": usage, "tools": [], "results": [], "humans": humans, "gaps": gaps}
        w = M.compute_week(label, data, CFG, TZ, None, None)
        d = X.build({label: json.loads(json.dumps(w))}, CFG, label)
        row = d["weekly"][0]
        du = d["daily_usage"]
        self.assertEqual(sum(r["messages"] for r in du), row["messages"])
        self.assertEqual(sum(r["output_tokens"] for r in du), row["output_tokens"])
        self.assertAlmostEqual(sum(r["list_price_cost_usd_k"] for r in du), row["list_price_cost_usd_k"])
        self.assertAlmostEqual(sum(r["cycle_h"] for r in du), row["cycle_total_h"])
        self.assertAlmostEqual(sum(r["polling_h"] for r in du), row["cycle_polling_h"])
        dh = d["daily_human"]
        self.assertAlmostEqual(sum(r["hands_on_base_h"] for r in dh), row["hands_on_base_h"])
        self.assertEqual(sum(r["prompts"] for r in dh), row["typed_prompts"])
        by_day = {}
        for r in dh:
            by_day[r["day"]] = by_day.get(r["day"], 0) + r["hands_on_base_h"]
        for day, v in w["hands_on"]["by_day"].items():
            self.assertAlmostEqual(by_day.get(day, 0), v["base"])

    def test_write_is_atomic_files_and_config_note(self):
        out = tempfile.mkdtemp()
        self.addCleanup(lambda: shutil.rmtree(out, ignore_errors=True))
        import usage_report as U
        label = "2026-W50"
        w = M.compute_week(label, {"usage": [], "tools": [], "results": [], "humans": [], "gaps": []}, CFG, TZ, None, None)
        U.write_exports(out, CFG, {label: json.loads(json.dumps(w))}, label)
        self.assertTrue(os.path.exists(os.path.join(out, "usage-data.json")))
        c = json.load(open(os.path.join(out, "config.json")))
        self.assertEqual(list(c)[0], "_note")
        self.assertEqual(U.privacy_scan(out), [])
        self.assertEqual(len(U.load_weeks(out)), 0)


if __name__ == "__main__":
    unittest.main()
