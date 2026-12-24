"""Month by month from the first month of the history to the last stored week: one row per month, June 2026 (the changeover) in two rows.

Up to the day before the first measured week a row is copied from the history (`monthly`). From that week on:
  commits, lines written, issues, total lines   same calculation as the history, so one definition covers the whole table;
  hands-on, Claude working time, list-price cost   from the stored weeks, by day (exact);
  pull requests merged   from the stored weekly pull-request lists, by merge time;
  equivalent hours and cost   the weekly report's figures; a week that spans two months is divided by its number of days in each;
  Copilot   the yearly billing report, all Copilot lines of the month. It has no days, so the figure is for the whole month.
Missing data is null, never zero: a month with a missing week has no figures that come from the weeks."""
import datetime as dt
import glob
import os

import github as G
import hist_common as H
import weeks as W

LEVELS = ("low", "base", "high")
MEASURED = ("commits", "commits_ai_builder_bots", "lines_touched", "issues_created", "issues_closed")


def stored_weeks(out):
    res = {}
    for p in glob.glob(os.path.join(out, "weeks", "*.json")):
        d = H.load_json(p)
        if isinstance(d, dict) and d.get("week"):
            res[d["week"]] = d
    return res


def last_day(weeks, end):
    """The Sunday of the newest stored week after `end` (the last day of the history), or None."""
    days = [W.week_monday(l) + dt.timedelta(days=6) for l in weeks]
    days = [d for d in days if d > end]
    return max(days) if days else None


def since_months(end, last):
    first = end + dt.timedelta(days=1)
    return H.month_range(H.month_key(first.year, first.month), H.month_key(last.year, last.month))


def copilot_usage(body, mo):
    """All Copilot lines of one month in a yearly usage report: (quantity, unit, list value in USD), or None when there is none.
    GitHub moved from premium requests to AI credits in June 2026; a month that holds both has the unit "mixed"."""
    q = g = 0.0
    units = set()
    for it in (body or {}).get("usageItems") or []:
        if str(it.get("product") or "").lower() != "copilot" or str(it.get("date") or "")[:7] != mo:
            continue
        q += float(it.get("quantity") or 0)
        g += float(it.get("grossAmount") or 0)
        units.add("credits" if "credit" in str(it.get("unitType") or "").lower() else "requests")
    if not units:
        return None
    return q, (units.pop() if len(units) == 1 else "mixed"), g


def from_history(r, end):
    first = dt.date(*H.parse_month(r["month"]), 1)
    row = {"month": r["month"], "from": first.isoformat(), "to": (first + dt.timedelta(days=r["period_days"] - 1)).isoformat(), "basis": "git"}
    for key in MEASURED + ("total_lines_of_code", "prs_merged"):
        row[key] = r[key]
    for l in LEVELS:
        row["hands_on_%s_h" % l] = r["est_hands_on_%s_h" % l]
        row["equivalent_hours_%s" % l] = r["est_equivalent_hours_%s" % l]
        row["equivalent_cost_%s_usd_k" % l] = r["est_equivalent_cost_%s_usd_k" % l]
    row["claude_working_h"] = row["claude_list_price_usd_k"] = None
    row["copilot_quantity"] = r["copilot_premium_requests"]
    row["copilot_unit"] = None if r["copilot_premium_requests"] is None else "requests"
    row["copilot_list_value_usd_k"] = r["copilot_list_value_usd_k"]
    row["copilot_whole_month"] = r["copilot_whole_month_figure"]
    return row


def week_figures(weeks, pr_lists, lo, hi, tz):
    """The figures of the days lo..hi (dates, inclusive) that come from the stored weeks; None for all of them when a week is missing."""
    keys = (["hands_on_%s_h" % l for l in LEVELS] + ["equivalent_hours_%s" % l for l in LEVELS] + ["equivalent_cost_%s_usd_k" % l for l in LEVELS]
            + ["claude_working_h", "claude_list_price_usd_k", "prs_merged"])
    res = dict.fromkeys(keys, 0.0)

    def add(key, v):
        res[key] = None if v is None or res[key] is None else res[key] + v
    mon = lo - dt.timedelta(days=lo.weekday())
    while mon <= hi:
        iso = mon.isocalendar()
        label = W.week_label(iso[0], iso[1])
        w = weeks.get(label)
        if w is None:
            return dict.fromkeys(keys)
        days = [d.isoformat() for d in (mon + dt.timedelta(days=i) for i in range(7)) if lo <= d <= hi]
        inside = set(days)
        for l in LEVELS:
            add("hands_on_%s_h" % l, sum(v[l] for d, v in w["hands_on"]["by_day"].items() if d in inside))
            eq = w["equivalent"]
            add("equivalent_hours_%s" % l, None if eq["partial"] else eq["total_hours"][l] * len(days) / 7.0)
            add("equivalent_cost_%s_usd_k" % l, None if eq["partial"] else eq["total_cost"][l] / 1000.0 * len(days) / 7.0)
        use = [u for u in w["daily"]["usage"] if u["day"] in inside]
        add("claude_working_h", sum(u["cycle_h"] for u in use))
        add("claude_list_price_usd_k", sum(u["cost"] for u in use) / 1000.0)
        prs = pr_lists.get(label)
        add("prs_merged", None if prs is None else sum(1 for p in prs if H.day_of_epoch(W.parse_ts(p["mergedAt"]), tz) in inside))
        mon += dt.timedelta(days=7)
    if res["prs_merged"] is not None:
        res["prs_merged"] = int(res["prs_merged"])
    return res


def build(out, tz, monthly, measured, weeks, end, last, usage_bodies):
    """monthly: the history rows. measured: history.aggregate rows for since_months(end, last), whole months cut at `last`.
    usage_bodies: {year: yearly billing answer body or None}."""
    rows = [from_history(r, end) for r in monthly]
    if last is None:
        return rows
    pr_lists = {l: (G.load_cache(out, l) or {}).get("prs") for l in weeks}
    before = {r["month"]: r for r in monthly}
    for m in measured:
        mo = m["month"]
        y, n = H.parse_month(mo)
        lo = max(dt.date(y, n, 1), end + dt.timedelta(days=1))
        hi = min(dt.date(y, n, H.days_in_month(mo)), last)
        row = {"month": mo, "from": lo.isoformat(), "to": hi.isoformat(), "basis": "transcripts"}
        old = before.get(mo)
        for key in MEASURED:  # the changeover month: take off what its first row already shows
            row[key] = None if m[key] is None or (old and old[key] is None) else m[key] - (old[key] if old else 0)
        row["total_lines_of_code"] = m["total_lines_of_code"]
        row.update(week_figures(weeks, pr_lists, lo, hi, tz))
        body = usage_bodies.get(y)
        cu = copilot_usage(body, mo)
        row["copilot_quantity"] = cu[0] if cu else (0.0 if body is not None else None)
        row["copilot_unit"] = cu[1] if cu else None
        row["copilot_list_value_usd_k"] = cu[2] / 1000.0 if cu else (0.0 if body is not None else None)
        row["copilot_whole_month"] = bool(cu) and (lo.day != 1 or hi.day != H.days_in_month(mo))
        if row["copilot_whole_month"]:  # the use may fall in the earlier part of the month: a zero there is not known
            for r in rows:
                if r["month"] == mo and not r["copilot_quantity"]:
                    r["copilot_quantity"] = r["copilot_unit"] = r["copilot_list_value_usd_k"] = None
        rows.append(row)
    return rows
