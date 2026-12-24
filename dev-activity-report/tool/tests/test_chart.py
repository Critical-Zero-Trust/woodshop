import datetime as dt
import os
import re
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import hist_common as H  # noqa: E402
import history_fetch as HF  # noqa: E402
import render_chart as RC  # noqa: E402
import weekly_series as WS  # noqa: E402
import weeks as W  # noqa: E402

TZ = ZoneInfo("America/Chicago")
END = dt.date(2026, 6, 14)


def point(a, b, basis, n=10, **kw):
    r = {"month": a[:7], "from": a, "to": b, "basis": basis, "commits": n, "lines_touched": n * 100, "total_lines_of_code": 5000 + n,
         "issues_created": 0, "issues_closed": 1, "prs_merged": 2, "hands_on_low_h": n / 2, "hands_on_base_h": n, "hands_on_high_h": n * 2,
         "claude_working_h": None if basis == "git" else 40.0}
    r.update(kw)
    return r


TIMELINE = [point("2026-05-01", "2026-05-31", "git"), point("2026-06-01", "2026-06-14", "git", 3), point("2026-06-15", "2026-06-30", "transcripts", 4),
            point("2026-07-01", "2026-07-26", "transcripts", 20)]


def weekly():
    res = []
    for l in WS.labels("2026-05", dt.date(2026, 7, 26)):
        m = W.week_monday(l)
        res.append(dict(point(m.isoformat(), (m + dt.timedelta(days=6)).isoformat(), "git" if m <= END else "transcripts"), week=l))
    return res


class Html(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.tags, self.stack = [], []
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        if tag not in ("input", "br", "path"):
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag != "path":
            assert self.stack.pop() == tag, tag


class TestSeries(unittest.TestCase):
    def test_labels_cover_the_first_month_and_the_last_day(self):
        ls = WS.labels("2021-11", dt.date(2021, 12, 31))
        self.assertEqual((ls[0], ls[-1]), ("2021-W44", "2021-W52"))
        self.assertEqual(WS.labels("2027-01", dt.date(2027, 1, 5)), ["2026-W53", "2027-W01"])

    def test_no_week_before_week_one(self):
        self.assertEqual(WS.labels("2026-01", dt.date(2026, 1, 20), "2026-W03"), ["2026-W03", "2026-W04"])  # the month begins in W01
        self.assertEqual(WS.labels("2025-11", dt.date(2026, 1, 7), "2026-W02"), ["2026-W02"])
        self.assertEqual(WS.labels("2025-11", dt.date(2026, 1, 7), "2026-W09"), [])

    def test_pull_requests_by_local_merge_week_and_unknown_is_null(self):
        with tempfile.TemporaryDirectory() as out:
            H.atomic_json(os.path.join(HF.gh_dir(out), "prs-2026-05.json"),
                          {"body": {"count": 2, "merged_at": ["2026-05-11T02:00:00Z", "2026-05-11T12:00:00Z"]}})  # Sunday evening, Monday
            H.atomic_json(os.path.join(HF.gh_dir(out), "prs-2026-04.json"), {"body": {"count": 1}})
            rows = []
            for l in ("2026-W16", "2026-W19", "2026-W20", "2026-W25"):
                r = dict.fromkeys(WS.COUNTS, 1)
                r.update({"month": l, "est_hands_on_low_h": 1, "est_hands_on_base_h": 2, "est_hands_on_high_h": 3})
                rows.append(r)
            res = WS.build(out, TZ, rows, {}, {"2026-04": 1, "2026-05": 2, "2026-06": 0}, END)
        self.assertEqual([r["prs_merged"] for r in res], [None, 1, 1, None])
        self.assertEqual([r["hands_on_base_h"] for r in res], [2, 2, 2, None])  # the last one is a missing stored week
        self.assertEqual([r["basis"] for r in res], ["git"] * 3 + ["transcripts"])

    def test_merge_times_are_paged_and_left_out_when_incomplete(self):
        pages = [{"search": {"issueCount": 3, "nodes": [{"mergedAt": "b"}, {"mergedAt": "a"}], "pageInfo": {"hasNextPage": True, "endCursor": "x"}}},
                 {"search": {"issueCount": 3, "nodes": [{"mergedAt": "c"}], "pageInfo": {"hasNextPage": False}}}]
        seen = []
        self.assertEqual(HF.merged_answer("q", lambda q, v: seen.append(v["after"]) or pages[len(seen) - 1]), {"count": 3, "merged_at": ["a", "b", "c"]})
        self.assertEqual(seen, [None, "x"])
        self.assertEqual(HF.merged_answer("q", lambda q, v: {"search": {"issueCount": 2}}), {"count": 2})
        self.assertTrue(HF.lacks_times({"body": {"count": 2}}))
        self.assertFalse(HF.lacks_times({"body": {"count": 0}}))
        self.assertFalse(HF.lacks_times(None))


class TestChart(unittest.TestCase):
    def setUp(self):
        self.page = RC.chart(TIMELINE, weekly(), "2026-W18")

    def test_scale_is_logarithmic_with_a_place_for_zero(self):
        self.assertEqual(RC.height(0, 999), 0)
        self.assertAlmostEqual(RC.height(999, 999), 100)
        self.assertAlmostEqual(RC.height(99, 999), 200 / 3)
        self.assertAlmostEqual(RC.height(9, 999), 100 / 3)

    def test_changeover_month_is_added_up_once(self):
        m = RC.months(TIMELINE)
        self.assertEqual([r["month"] for r in m], ["2026-05", "2026-06", "2026-07"])
        self.assertEqual((m[1]["commits"], m[1]["total_lines_of_code"], m[1]["hands_on_high_h"], m[1]["claude_working_h"], m[1]["to"]), (7, 5004, 14, 40.0, "2026-06-30"))
        self.assertEqual(TIMELINE[1]["commits"], 3)

    def test_well_formed_no_script_and_every_control_has_a_target(self):
        h = Html(self.page)
        self.assertEqual(h.stack, [])
        self.assertNotIn("<script", self.page)
        self.assertFalse([a for _, a in h.tags if any(k.startswith("on") for k in a)])
        ids = [a["id"] for t, a in h.tags if t == "input"]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(set(a["for"] for t, a in h.tags if t == "label"), set(ids))
        self.assertEqual(ids, ["c%d" % i for i in range(8)] + ["z0", "z1", "z2", "z3"])
        self.assertEqual(len([1 for t, a in h.tags if t == "input" and a["type"] == "radio" and "checked" in a]), 1)

    def test_stored_weeks_before_week_one_are_left_out(self):
        for public in (False, True):
            page = RC.chart(TIMELINE, weekly(), "2026-W20", public=public)  # the stored rows start in W18
            views = page.split('<div class="v z">')[1:]
            self.assertEqual(re.findall(r"Wk (\d+)<", views[0])[0], "1")
            self.assertEqual(Html(page).stack, [])
            self.assertEqual(RC.chart(TIMELINE, weekly(), "2027-W01", public=public) == "", public)

    def test_each_view_has_six_weeks_that_hold_the_month(self):
        views = self.page.split('<div class="v z">')[1:]
        self.assertEqual([re.findall(r"Wk (\d+)<", v) for v in views],
                         [["1", "2", "3", "4", "5", "6"], ["6", "7", "8", "9", "10", "11"], ["8", "9", "10", "11", "12", "13"]])
        for v in views:
            self.assertEqual(v.count('class="tp'), 6)
        for n in (28, 262):
            for first in range(n):
                a = RC.window(first, n)
                self.assertTrue(0 <= a <= n - 6 and a <= first)

    def test_values_ranges_and_missing_data(self):
        self.assertIn("<em>%s (%s to %s)</em>" % tuple(RC.RN.sig2(v) for v in (10, 5, 20)), self.page)
        self.assertIn("<em>no data</em>", self.page)
        r = point("2026-05-01", "2026-05-31", "git", commits=None)
        self.assertEqual(RC.value(r, "commits"), "no data")

    def test_gaps_break_the_line_and_estimates_are_dashed(self):
        rows = [point("2026-05-01", "", "git", commits=c) for c in (1, 2, None, 3)] + [point("2026-07-01", "", "transcripts")]
        self.assertEqual(RC.paths(rows, "commits", 100, "s0").count("<path"), 2)
        p = RC.paths(rows, "hands_on_base_h", 100, "s6")
        self.assertEqual((p.count("<path"), p.count(" est")), (2, 1))
        self.assertIn("h0", RC.paths([rows[0], rows[2]], "commits", 100, "s0"))

    def test_without_weekly_data_there_is_no_zoom(self):
        page = RC.chart(TIMELINE, None, "2026-W18")
        self.assertEqual(Html(page).stack, [])
        self.assertNotIn('for="z', page)
        self.assertEqual(RC.chart(TIMELINE[:1], None, "2026-W18"), "")


if __name__ == "__main__":
    unittest.main()
