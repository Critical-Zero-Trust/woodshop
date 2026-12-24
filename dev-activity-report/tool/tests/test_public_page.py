"""The public copy of the page: nothing private in it, labels that never change, and the private page untouched."""
import copy
import json
import os
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import public_page as PP  # noqa: E402
import render as RN  # noqa: E402
import render_chart as RC  # noqa: E402

FIRST = "2021-W44"
LAB = {"projects": {"Alpha": "Project A", "Beta-Works": "Project B"},
       "repositories": {"someone/alpha-core": "Repository 1", "someone/alpha": "Repository 2", "acme-org/tool.kit": "Repository 3"},
       "phrases": {"secret sauce lists": "reference lists"}}
CFG = {"prices": {"opus-5-5": {}}, "project_rules": [{"contains": "BetaFolder", "name": "Beta-Works"}],
       "code_repos": {"owner": "someone", "extra": ["acme-org/tool.kit"], "shared_repos": [], "owner_author_regex": "someone|Jane Q"}}


def week(**kw):
    w = {"efficiency": {"by_model": {}}, "usage": {}, "cycle": {"by_model": {}, "by_project": {"Alpha": 1.0, "other": 2.0}}, "hands_on": {"by_project": {"Beta-Works": 1.0}},
         "code": {"repos": [{"repo": "someone/alpha-core"}, {"repo": "someone/alpha"}]},
         "github": {"top_prs": [{"repo": "someone/alpha", "number": 7, "title": "feat: a <hidden> thing"}]}}
    w.update(kw)
    return w


class Dates(unittest.TestCase):
    def test_dates_in_the_tools_own_sentences_are_taken_out(self):
        def undated(t):
            for rx, b in PP.UNDATED:
                t = rx.sub(b, t)
            return t
        self.assertEqual(undated("but the earliest commit found is from 2026-01-07. The numbers"), "but the earliest commit found is from another week. The numbers")
        for t in ("Pull-request data is from 2026-01-07.", "the pull-request data is from 2026-01-07T10:00:00Z."):
            self.assertRegex(undated(t), "ull-request data is from an earlier run\\.$")

        self.assertEqual(undated("tool (stored copy from 2026-12-23), x (stored copy from an earlier run)"), "tool (stored copy), x (stored copy)")
        self.assertEqual(undated("day 2026-12-15 has 1001 merged PRs"), "one day has 1001 merged PRs")

    def test_guard_knows_written_dates_and_times(self):
        def hits(t):
            return [k for k, rx in PP.FORBIDDEN if rx.search(t)]
        for t in ("Measured on Dec 16, 2026", "since Dec 16", "as of 16 December 2026", "at 9 pm", "9.30 a.m.", "9:30"):
            self.assertTrue(hits(t), t)
        for t in ("Dec 14 to Dec 20, 2026", "before Jun 15, 2026", "15 / 45 / 120 minutes", "12 amounts"):
            self.assertEqual(hits(t), [], t)


class Labels(unittest.TestCase):
    def test_unknown_names_are_refused_and_named(self):
        for w in (week(cycle={"by_model": {}, "by_project": {"Gamma": 1}}), week(code={"repos": [{"repo": "someone/newrepo"}]})):
            with self.assertRaises(PP.Refused) as c:
                PP.swaps(w, CFG, LAB)
            self.assertRegex(str(c.exception), "Gamma|someone/newrepo")

    def test_a_label_used_twice_is_refused(self):
        lab = copy.deepcopy(LAB)
        lab["repositories"]["someone/alpha"] = "Repository 1"
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "l.json")
            with open(p, "w") as f:
                json.dump(lab, f)
            with self.assertRaises(PP.Refused):
                PP.load_labels(p)

    def test_longest_name_first_and_only_whole_names(self):
        t = "alpha-core, alpha, tool.kit, alphabet"
        for name, label in PP.swaps(week(), CFG, LAB):
            t = PP._word(name).sub(label, t)
        self.assertEqual(t, "Repository 1, Repository 2, Repository 3, alphabet")

    def test_the_label_does_not_depend_on_the_week(self):
        a = dict(PP.swaps(week(), CFG, LAB))
        b = dict(PP.swaps(week(code=None, github=None), CFG, LAB))
        self.assertEqual(a, b)

    @unittest.skipUnless(os.path.exists(PP.LABELS), "the label list is private and is not in the published copy")
    def test_the_real_list_is_numbered_without_gaps(self):
        lab = PP.load_labels()
        self.assertEqual(list(lab["repositories"].values()), ["Repository %d" % (i + 1) for i in range(len(lab["repositories"]))])
        self.assertEqual(list(lab["projects"].values()), ["Project %s" % chr(65 + i) for i in range(len(lab["projects"]))])


class Check(unittest.TestCase):
    def reasons(self, text):
        return PP.check("<body>%s</body>" % text, week(), CFG, LAB)

    def test_a_clean_text_passes(self):
        self.assertEqual(self.reasons("Week 268, Dec 14 to Dec 20, 2026: 1,234 lines, ratio 1.5. Repository 1."), [])

    def test_each_private_thing_is_caught(self):
        for bad in ("alpha-core", "ALPHA", "Jane Q", "acme-org", "BetaFolder", "at 09:49", "on Monday", "Sun 3", "CST", "Europe/Paris", "/Users" "/x", "a" "@b.co",
                    "your login", "secret sauce lists", "feat: a &lt;hidden&gt; thing", "<script>", '<img src="x">', "https://example.com/x",
                    "<h2>Code and issues by repository</h2>", "<h2>Hands-on time by day</h2>",
                    "<h3>By year</h3>", "<h2>Month by month, Nov 2021</h2>", "Equivalent cost", "GSA rates"):
            self.assertTrue(self.reasons(bad), bad)

    def test_wording_has_no_words_to_the_owner(self):
        for _, new in PP.WORDING:
            self.assertIsNone(re.search(r"\byou", new), new)

    def test_build_refuses_a_page_that_still_holds_a_name(self):
        old = RN.render_week
        try:
            RN.render_week = lambda *a, **k: "<h2>This week at a glance</h2> at 10:15"
            with self.assertRaises(PP.Refused):
                PP.build(week(), None, None, CFG, FIRST, LAB)
            RN.render_week = lambda *a, **k: "<h2>This week at a glance</h2> alpha and all repositories; shared ones count yours only"
            page = PP.build(week(), None, None, CFG, FIRST, LAB)
            arn = "arn:aws:bedrock:us-east-1:123456789012:profile/big&bank"
            RN.render_week = lambda *a, **k: "<h2>This week at a glance</h2> %s opus-5-5" % arn.replace("&", "&amp;")
            odd = PP.build(week(efficiency={"by_model": {arn: {}, "opus-5-5": {}}}), None, None, CFG, FIRST, LAB)
        finally:
            RN.render_week = old
        self.assertIn("other model opus-5-5", odd)
        self.assertIn("Repository 2 and all repositories; shared ones count the owner&#x27;s only", page.replace("owner's", "owner&#x27;s"))
        self.assertIn("neutral label", page)

    def test_a_week_without_github_data_still_makes_a_page(self):
        import metrics as M
        from tests.fixture_config import CFG as FULL
        from zoneinfo import ZoneInfo
        label = "2026-W50"
        w = M.compute_week(label, {"usage": [], "tools": [], "results": [], "humans": [], "gaps": []}, FULL, ZoneInfo(FULL["timezone"]), None, None)
        w["generated"] = "2026-12-14 09:30 CST"
        lab = {"projects": {r["name"]: "Project %d" % i for i, r in enumerate(FULL["project_rules"])},
               "repositories": {n: "Repository %d" % i for i, n in enumerate(FULL["code_repos"]["extra"])}}
        page = PP.build(w, M.trend({label: w}, label), None, FULL, FIRST, lab)
        self.assertIn("some inputs were not available", page)


class WholeWeeks(unittest.TestCase):
    def test_public_months_are_sums_of_whole_weeks(self):
        import render_chart as RC
        def wk(a, b, n):
            r = {s[0]: n for s in RC.SERIES}
            r.update({"from": a, "to": b, "hands_on_low_h": n, "hands_on_high_h": n, "basis": "git", "week": "x"})
            return r
        rows = RC.months_of_weeks([wk("2026-06-22", "2026-06-28", 1), wk("2026-06-29", "2026-07-05", 2), wk("2026-07-06", "2026-07-12", 4)])
        self.assertEqual([(r["month"], r["from"], r["to"], r["commits"], r["total_lines_of_code"]) for r in rows],
                         [("2026-06", "2026-06-22", "2026-06-28", 1, 1), ("2026-07", "2026-06-29", "2026-07-12", 6, 4)])


class Bridge(unittest.TestCase):
    """The public chart draws straight across zeros; the values stay."""
    def rows(self, vals):
        return [dict({k[0]: 0 for k in RC.SERIES}, commits=v, basis="git") for v in vals]

    def draw(self, vals):
        return [r["draw"]["commits"] for r in RC.bridge(self.rows(vals))]

    def test_zeros_between_activity_lie_on_the_straight_line(self):
        d = self.draw([9, 0, 999])
        self.assertAlmostEqual(d[1], 99.0)
        self.assertAlmostEqual(RC.height(d[1], 999), (RC.height(9, 999) + RC.height(999, 999)) / 2)

    def test_zeros_at_the_ends_and_missing_data_are_not_drawn(self):
        self.assertEqual(self.draw([0, 5, 0, 0]), [None, 5, None, None])
        self.assertEqual(self.draw([5, 0, None, 0, 5]), [5, None, None, None, 5])
        self.assertEqual(self.draw([0, 0]), [None, None])

    def test_the_values_do_not_change_and_a_zero_gets_no_dot(self):
        src = self.rows([9, 0, 999])
        res = RC.bridge(src)
        self.assertEqual([r["commits"] for r in res], [9, 0, 999])
        self.assertNotIn("draw", src[0])
        page = RC.plot(res, ["a", "b", "c"], 1300)
        self.assertEqual(page.count('<i class="s0"'), 2)
        self.assertIn("Commits<em>0</em>", page)
        self.assertEqual(RC.plot(src, ["a", "b", "c"], 1300).count('<i class="s0"'), 3)

    def test_the_footnote_on_smoothing_is_marked_and_only_public(self):
        rows = [dict(r, month="2025-%02d" % m, **{"from": "2025-%02d-01" % m, "to": "2025-%02d-28" % m, "hands_on_low_h": 0, "hands_on_high_h": 0})
                for m, r in enumerate(self.rows([9, 0, 999]), 1)]
        weekly = [dict(r, **{"week": k, "from": d, "to": e}) for r, k, d, e in zip(rows, ("2025-W02", "2025-W06", "2025-W10"), ("2025-01-06", "2025-02-03", "2025-03-03"), ("2025-01-12", "2025-02-09", "2025-03-09"))]
        self.assertEqual(RC.chart(rows, None, FIRST, public=True), "")  # no weeks, no public chart
        pub, prv = RC.chart(rows, weekly, FIRST, public=True), RC.chart(rows, None, FIRST)
        self.assertIn(", 2025*</b>", pub)
        self.assertIn("* How the lines are smoothed", pub)
        self.assertNotIn("*", prv)


if __name__ == "__main__":
    unittest.main()
