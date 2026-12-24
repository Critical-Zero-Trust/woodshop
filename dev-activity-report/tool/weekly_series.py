"""One row per calendar week from the start of the history to the last stored week: the points of the chart's six-week view.
Commits, lines, issues and total lines come from history.aggregate, run with weeks as periods, so they follow the table's rules.
Missing data is null, never zero."""
import datetime as dt

import hist_common as H
import timeline as TL
import weeks as W

COUNTS = ("commits", "lines_touched", "total_lines_of_code", "issues_created", "issues_closed")


def label_of_day(day):
    iso = day.isocalendar()
    return W.week_label(iso[0], iso[1])


def labels(first_month, last, first_week=None):
    """Every week from the one that holds the first day of `first_month` to the one that holds `last`, but none before week 1 (`first_week`)."""
    a, b = label_of_day(dt.date(*H.parse_month(first_month), 1)), label_of_day(last)
    a = max(a, first_week or a)
    return W.week_range(a, b) if a <= b else []


def merged_by_week(out, tz, prs):
    """({week: merged pull requests}, months without merge days) from the stored monthly answers. prs: {month: count or None}."""
    import history_fetch as HF
    import os
    res, unknown = {}, set()
    for mo, n in prs.items():
        if n == 0:
            continue
        times = ((H.load_json(os.path.join(HF.gh_dir(out), "prs-%s.json" % mo)) or {}).get("body") or {}).get("merged_at")
        if n is None or times is None:
            unknown.add(mo)
            continue
        for t in times:
            l = W.week_of_epoch(W.parse_ts(t), tz)
            res[l] = res.get(l, 0) + 1
    return res, unknown


def build(out, tz, rows, stored, prs, end):
    """rows: history.aggregate(..., weeks=True). stored: the weekly reports by label. prs: monthly counts. end: last day of the history."""
    import github as G
    early, unknown = merged_by_week(out, tz, prs)
    res = []
    for r in rows:
        mon = W.week_monday(r["month"])
        sun = mon + dt.timedelta(days=6)
        row = {"week": r["month"], "from": mon.isoformat(), "to": sun.isoformat(), "basis": "git" if mon <= end else "transcripts"}
        for key in COUNTS:
            row[key] = r[key]
        if row["basis"] == "git":
            for l in TL.LEVELS:
                row["hands_on_%s_h" % l] = r["est_hands_on_%s_h" % l]
            row["claude_working_h"] = None
            months = {H.month_key(d.year, d.month) for d in (mon, sun)}
            row["prs_merged"] = None if months & unknown else early.get(r["month"], 0)
        else:
            w = stored.get(r["month"])
            f = TL.week_figures(stored, {r["month"]: (G.load_cache(out, r["month"]) or {}).get("prs")} if w else {}, mon, sun, tz)
            for key in ["hands_on_%s_h" % l for l in TL.LEVELS] + ["claude_working_h", "prs_merged"]:
                row[key] = f[key]
        res.append(row)
    return res
