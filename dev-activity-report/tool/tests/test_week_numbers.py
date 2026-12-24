"""Week numbers of the Development Activity Report, and the page's statement of where its data comes from."""
import datetime as dt
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import export as X  # noqa: E402
import history as HI  # noqa: E402
import metrics as M  # noqa: E402
import render as RN  # noqa: E402
import weeks as W  # noqa: E402
from test_history import CFG, TZ, crow, ep, synthetic_history, tiny_week  # noqa: E402

FIRST = "2021-W44"


class TestNumbers(unittest.TestCase):
    def test_fixed_points(self):
        self.assertEqual(CFG["week_numbering"]["first_week"], FIRST)
        self.assertEqual(W.week_monday(FIRST), dt.date(2021, 11, 1))
        for label, n in ((FIRST, 1), ("2021-W45", 2), ("2021-W52", 9), ("2022-W01", 10), ("2026-W25", 242), ("2026-W51", 268), ("2026-W53", 270), ("2027-W01", 271)):
            self.assertEqual(W.week_number(label, FIRST), n, label)

    def test_no_gap_no_repeat_and_back_again_over_ten_years(self):
        labels = W.week_range(FIRST, "2031-W50")
        self.assertEqual([W.week_number(l, FIRST) for l in labels], list(range(1, len(labels) + 1)))
        self.assertEqual([W.label_of_number(i + 1, FIRST) for i in range(len(labels))], labels)

    def test_either_form_is_accepted_and_bad_ones_refused(self):
        self.assertEqual(W.resolve_week("268", FIRST), "2026-W51")
        self.assertEqual(W.resolve_week("2026-W51", FIRST), "2026-W51")
        for bad in ("0", "W51", "2026-W60", "week 3"):
            self.assertRaises(ValueError, W.resolve_week, bad, FIRST)
        self.assertRaises(ValueError, W.week_number, "2021-W43", FIRST)


class TestEvidence(unittest.TestCase):
    def test_earliest_counted_commit_decides(self):
        own, shared = {"full": "o/a", "shared": False}, {"full": "x/s", "shared": True}
        ph = CFG["history"]["placeholder_epochs"][0]
        rows = {"o/a": [crow("a1", ep(2022, 1, 5, 9)), crow("a2", ph)], "x/s": [crow("s1", ep(2020, 1, 1, 9), own=0), crow("s2", ep(2021, 11, 7, 23))]}
        self.assertEqual(HI.first_activity(CFG, TZ, [own, shared], rows), {"day": "2021-11-07", "week": FIRST, "week_1_in_use": FIRST})
        self.assertIsNone(HI.first_activity(CFG, TZ, [own], {"o/a": None}))


class TestPageAndExport(unittest.TestCase):
    def setUp(self):
        self.stored = {l: tiny_week(l) for l in ("2026-W50", "2026-W51")}
        self.tr = M.trend(self.stored, "2026-W51")

    def page(self, hist=None, first=FIRST):
        return RN.render_week(self.stored["2026-W51"], self.tr, hist, 18, first)

    def test_title_header_and_trend_use_the_number(self):
        p = self.page()
        self.assertIn("<title>Development Activity Report, week 268</title>", p)
        self.assertIn("<h1>Development Activity Report, week 268</h1>", p)
        self.assertIn("Dec 14 to Dec 20, 2026", p)
        self.assertIn("Week 1 is Nov 1 to Nov 7, 2021", p)
        self.assertIn("<th>Wk 267<small>Dec 7</small></th><th>Wk 268<small>Dec 14</small></th>", p)
        self.assertIn("covers weeks 267 to 268", p)
        self.assertNotIn("Claude usage report", p)
        self.assertEqual(re.findall(r"20\d\d-W\d\d", p), ["2026-W51"])  # the calendar label appears once, where the data source is stated

    def test_every_page_states_how_the_data_was_obtained(self):
        p = self.page().split("How the data was obtained and calculated")[1].split("The method in detail")[0]
        for word in ("Hands-on hours", "Claude working hours", "Equivalent hours and cost", "List-price cost", "Pull requests", "Issues", "Commits and lines of code",
                     "Copilot use", "Estimate", "Measured", "transcripts", "GitHub", "GSA"):
            self.assertIn(word, p)

    def test_warning_only_when_the_evidence_moved(self):
        h = synthetic_history()
        for week, shown in ((FIRST, False), ("2021-W40", True)):
            h["about"]["first_activity"] = {"day": "2021-10-05", "week": week, "week_1_in_use": FIRST}
            self.assertEqual("Week numbers may be wrong" in self.page(h), shown)

    def test_export_has_the_number_next_to_every_label(self):
        d = X.build(self.stored, CFG, "2026-W51")
        for name, rows in d.items():
            if isinstance(rows, list):
                for r in rows:
                    self.assertEqual(r["week_number"], W.week_number(r["week"], FIRST), name)
        self.assertEqual([r["week_number"] for r in d["weekly"]], [267, 268])
        self.assertEqual(d["trend"]["rows"][0]["week_numbers"], [267, 268])
        self.assertEqual(d["about"]["week_numbering"]["week_1_starts"], "2021-11-01")
        json.dumps(d)


if __name__ == "__main__":
    unittest.main()
