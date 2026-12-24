import copy
import datetime as dt
import os
import re
import sys
import tempfile
import unittest
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import hist_common as H  # noqa: E402
import render_timeline as RT  # noqa: E402
import timeline as TL  # noqa: E402
import weeks as W  # noqa: E402

TZ = ZoneInfo("America/Chicago")
END = dt.date(2026, 6, 14)


def week(label, h=1.0, partial=False):
    mon = W.week_monday(label)
    days = [(mon + dt.timedelta(days=i)).isoformat() for i in range(7)]
    lv = lambda x: {"low": x / 2, "base": x, "high": x * 2}  # noqa: E731
    return {"week": label, "hands_on": {"by_day": {d: lv(h) for d in days}}, "equivalent": {"partial": partial, "total_hours": lv(70.0), "total_cost": lv(7000.0)},
            "daily": {"usage": [{"day": d, "cycle_h": 2.0, "cost": 3.0} for d in days for _ in range(2)]}}


def hist(mo, days, **kw):
    r = {"month": mo, "period_days": days, "commits": 5, "commits_ai_builder_bots": 1, "lines_touched": 100, "issues_created": 2, "issues_closed": 1,
         "total_lines_of_code": 1000, "prs_merged": 0, "copilot_premium_requests": None, "copilot_list_value_usd_k": None, "copilot_whole_month_figure": None}
    for l, f in (("low", 1), ("base", 2), ("high", 4)):
        r.update({"est_hands_on_%s_h" % l: f, "est_equivalent_hours_%s" % l: f * 10, "est_equivalent_cost_%s_usd_k" % l: f * 1.5})
    r.update(kw)
    return r


class TestTimeline(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.out = t.name
        self.weeks = {l: week(l) for l in W.week_range("2026-W25", "2026-W31")}  # 15 June to 2 August
        for l in self.weeks:
            H.atomic_json(os.path.join(self.out, "weeks", l + ".json"), self.weeks[l])
            H.atomic_json(os.path.join(self.out, "github", l + ".json"), {"prs": []})
        # merged 1 July 01:30 UTC = 30 June in Chicago; and 1 July 12:00 UTC
        H.atomic_json(os.path.join(self.out, "github", "2026-W27.json"), {"prs": [{"mergedAt": "2026-07-01T01:30:00Z"}, {"mergedAt": "2026-07-01T12:00:00Z"}]})
        self.last = TL.last_day(self.weeks, END)
        self.months = TL.since_months(END, self.last)
        self.monthly = [hist("2026-05", 31), hist("2026-06", 14)]
        self.measured = [hist(mo, 30, commits=20, lines_touched=900, issues_created=9, issues_closed=8, total_lines_of_code=5000) for mo in self.months]
        self.usage = {2026: {"usageItems": [
            {"product": "copilot", "date": "2026-06-01", "unitType": "AICredits", "quantity": 400, "grossAmount": 4.0},
            {"product": "actions", "date": "2026-07-01", "unitType": "Minutes", "quantity": 9, "grossAmount": 9.0}]}}

    def build(self, weeks=None, usage=None):
        return TL.build(self.out, TZ, self.monthly, self.measured, weeks or self.weeks, END, self.last, usage or self.usage)

    def test_rows_cover_every_day_once_with_the_changeover_split(self):
        rows = self.build()
        self.assertEqual([(r["from"], r["to"], r["basis"]) for r in rows], [
            ("2026-05-01", "2026-05-31", "git"), ("2026-06-01", "2026-06-14", "git"), ("2026-06-15", "2026-06-30", "transcripts"),
            ("2026-07-01", "2026-07-31", "transcripts"), ("2026-08-01", "2026-08-02", "transcripts")])

    def test_changeover_month_is_not_counted_twice(self):
        june2 = self.build()[2]
        self.assertEqual((june2["commits"], june2["lines_touched"], june2["issues_created"], june2["issues_closed"]), (15, 800, 7, 7))
        self.assertEqual(june2["total_lines_of_code"], 5000)

    def test_week_figures_add_up_to_the_weeks(self):
        rows = self.build()[2:]
        n = len(self.weeks)
        for key, per_week in (("hands_on_base_h", 7), ("hands_on_low_h", 3.5), ("claude_working_h", 28), ("claude_list_price_usd_k", 0.042),
                              ("equivalent_hours_base", 70), ("equivalent_cost_high_usd_k", 14)):
            self.assertAlmostEqual(sum(r[key] for r in rows), n * per_week, msg=key)
        self.assertAlmostEqual(rows[0]["equivalent_hours_base"], 160)  # 16 days of 10 hours

    def test_pull_requests_follow_the_local_merge_day(self):
        self.assertEqual([r["prs_merged"] for r in self.build()[2:]], [1, 1, 0])

    def test_missing_week_or_list_is_no_data_not_zero(self):
        w = copy.deepcopy(self.weeks)
        del w["2026-W29"]
        rows = self.build(weeks=w)
        july = rows[3]
        for k in ("hands_on_base_h", "claude_working_h", "equivalent_hours_base", "prs_merged"):
            self.assertIsNone(july[k], k)
        self.assertEqual(july["commits"], 20)
        self.assertIsNotNone(rows[2]["hands_on_base_h"])
        w = copy.deepcopy(self.weeks)
        w["2026-W29"]["equivalent"]["partial"] = True
        july = self.build(weeks=w)[3]
        self.assertIsNone(july["equivalent_hours_base"])
        self.assertIsNotNone(july["hands_on_base_h"])
        os.remove(os.path.join(self.out, "github", "2026-W29.json"))
        self.assertIsNone(self.build()[3]["prs_merged"])

    def test_copilot_units_and_missing_report(self):
        rows = self.build()
        self.assertEqual((rows[2]["copilot_quantity"], rows[2]["copilot_unit"], rows[2]["copilot_whole_month"]), (400, "credits", True))
        self.assertEqual(rows[3]["copilot_quantity"], 0)
        self.monthly[1]["copilot_premium_requests"] = 0.0
        self.assertIsNone(self.build()[1]["copilot_quantity"])  # June is billed as one month: a zero for 1 to 14 June is not known
        self.assertEqual(RT.copilot(rows[2]), "400\u2021<i>credits, $0.004k</i>")
        self.assertIn("under $0.001k", RT.copilot(dict(rows[2], copilot_list_value_usd_k=0.0003)))
        self.assertIsNone(self.build(usage={2026: None})[3]["copilot_quantity"])

    def test_no_stored_weeks_leaves_the_history_only(self):
        self.assertIsNone(TL.last_day({}, END))
        self.assertEqual(len(TL.build(self.out, TZ, self.monthly, [], {}, END, None, {})), 2)

    def test_page_has_every_row_one_line_and_no_script(self):
        self.monthly.insert(0, hist("2025-12", 31))
        page = RT.section({"timeline": self.build()})
        self.assertEqual(page.count("<details"), 2)
        self.assertEqual(page.count("<details open"), 1)
        self.assertLess(page.index("<b>2026</b>"), page.index("<b>2025</b>"))
        self.assertEqual(page.count('<tr class="line">'), 1)
        above, below = page.split('<tr class="line">')
        self.assertIn("Jun 15\u201330, 2026", above)
        self.assertIn("Jun 1\u201314, 2026", below)
        self.assertIn("Dec 2025", below)
        for r in re.findall(r'<tr class="(?:git|transcripts)">.*?</tr>', page):
            self.assertEqual(r.count("<td"), len(RT.HEAD))
        self.assertNotIn("<script", page.lower())
        self.assertEqual(RT.section(None), "")
        self.assertEqual(RT.section({"_error": "x"}), "")

    def test_page_warns_about_months_without_pull_requests(self):
        page = RT.section({"timeline": self.build()})
        self.assertIn("far too low for Aug 1\u20132, 2026", page)


if __name__ == "__main__":
    unittest.main()
