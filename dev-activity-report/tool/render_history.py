"""The "Before Claude Code" section of the weekly page. Pure function of history-data.json. No scripts, inline CSS only.
Measured values and estimates are visibly and verbally different: estimate columns sit under their own header, carry "est." in the
column name, show low to high with the base figure, and are drawn in italics with a dashed edge."""
import datetime as dt

import render as RN

HIST_CSS = """
section.hist h3{font-size:1.05rem;margin:1.2em 0 .4em}
table.hist{font-size:.85rem}
table.hist th.meas{border-bottom:2px solid var(--acc)}
table.hist th.est,table.hist td.est{font-style:italic;border-left:2px dashed var(--acc2)}
table.hist th.est{border-bottom:2px dashed var(--acc2)}
table.hist th,table.hist td{padding:4px 6px}
table.hist td.num{text-align:right}
"""

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
NA = RN.NA


def month_name(mo):
    return "%s %s" % (MONTHS[int(mo[5:7]) - 1], mo[:4])


def day_name(iso):
    d = dt.date.fromisoformat(iso)
    return "%s %d, %d" % (MONTHS[d.month - 1], d.day, d.year)


def title(hd):
    p = hd["about"]["period"]
    return "Before Claude Code (%s to %s)" % (month_name(p["first_month"]), day_name(p["last_day"]))


def n0(v):
    return NA if v is None else format(v, ",.0f")


def est2(lo, base, hi, unit=""):
    """Estimates to two significant digits: 6,100 (3,100 to 13,000)."""
    if base is None or lo is None or hi is None:
        return NA
    return "%s (%s to %s)%s" % (RN.sig2(base), RN.sig2(lo), RN.sig2(hi), unit)


def cost2(lo, base, hi):
    """Equivalent cost: the fields are in thousands of dollars."""
    if base is None or lo is None or hi is None:
        return NA
    return "$%sk (%s to %s)" % (RN.sig2(base), RN.sig2(lo), RN.sig2(hi))


def usdk(v):
    return NA if v is None else RN.usd_k(v * 1000)


def copilot_req(row):
    v = row.get("copilot_premium_requests")
    if v is None:
        return NA
    marks = ("\u2020" if row.get("copilot_source") == "recorded_by_hand" else "") + ("\u2021" if row.get("copilot_whole_month_figure") else "")
    if row.get("copilot_reported_zero"):
        return "0 reported" + ("*" if row.get("copilot_zero_caveat") else "") + marks
    return format(v, ",.0f") + marks


def pairs(a, b):
    return NA if a is None or b is None else "%s / %s" % (format(a, ",.0f"), format(b, ",.0f"))


def _tbl(head_cells, rows, cls_first="", est=False):
    o = ['<div class="scroll"><table class="hist"><tr>']
    for i, h in enumerate(head_cells):
        o.append('<th class="%s">%s</th>' % ("est" if est and i else "", h))
    o.append("</tr>")
    for r in rows:
        o.append("<tr>")
        for i, c in enumerate(r):
            o.append('<td class="%s">%s</td>' % (("est" if est and i else "") + ("" if i == 0 else " num"), RN.e(c)))
        o.append("</tr>")
    o.append("</table></div>")
    return "".join(o)


def yearly_tables(hd):
    ys = hd["yearly"]
    meas = _tbl(["Year", "Commits", "of them Lovable", "Lines written", "Lines landed", "Lines at year end", "Active days", "Issues opened / closed", "PRs merged", "Copilot requests", "Copilot value"],
                [["%s (%d mo)" % (y["year"], y["months"]), n0(y["commits"]), n0(y["commits_ai_builder_bots"]), n0(y["lines_touched"]), n0(y["lines_touched_landed"]),
                  n0(y["total_lines_of_code_year_end"]), n0(y["active_days"]), pairs(y["issues_created"], y["issues_closed"]), n0(y["prs_merged"]),
                  NA if y["copilot_premium_requests"] is None else "%s (%d mo)" % (format(y["copilot_premium_requests"], ",.0f"), y["copilot_billing_months_available"]),
                  usdk(y["copilot_list_value_usd_k"])] for y in ys])
    est = _tbl(["Year", "Hands-on hours", "Equivalent hours", "Equivalent cost"],
               [[y["year"], est2(y["est_hands_on_low_h"], y["est_hands_on_base_h"], y["est_hands_on_high_h"]),
                 est2(y["est_equivalent_hours_low"], y["est_equivalent_hours_base"], y["est_equivalent_hours_high"]),
                 cost2(y["est_equivalent_cost_low_usd_k"], y["est_equivalent_cost_base_usd_k"], y["est_equivalent_cost_high_usd_k"])] for y in ys], est=True)
    return "<h4>Measured</h4>" + meas + '<h4 class="est">Estimates: base figure, then low to high</h4>' + est


def monthly_tables(hd, n):
    rows = hd["monthly"][-n:]
    outside = any(r.get("contributions_outside_scope") is not None for r in rows)  # P4: no empty column
    head = ["Month", "Commits", "of them Lovable", "Lines written", "Lines landed", "Lines at month end", "Active days", "PRs merged", "Copilot requests", "Copilot value"]
    if outside:
        head.append("GitHub commits outside scope")
    body = []
    for r in rows:
        c = [month_name(r["month"]), n0(r["commits"]), n0(r["commits_ai_builder_bots"]), n0(r["lines_touched"]), n0(r["lines_touched_landed"]), n0(r["total_lines_of_code"]),
             n0(r["active_days"]), n0(r["prs_merged"]), copilot_req(r), usdk(r["copilot_list_value_usd_k"])]
        if outside:
            c.append(n0(r["contributions_outside_scope"]))
        body.append(c)
    est = _tbl(["Month", "Hands-on hours", "Equivalent hours", "Equivalent cost"],
               [[month_name(r["month"]), est2(r["est_hands_on_low_h"], r["est_hands_on_base_h"], r["est_hands_on_high_h"]),
                 est2(r["est_equivalent_hours_low"], r["est_equivalent_hours_base"], r["est_equivalent_hours_high"]),
                 cost2(r["est_equivalent_cost_low_usd_k"], r["est_equivalent_cost_base_usd_k"], r["est_equivalent_cost_high_usd_k"])] for r in rows], est=True)
    return "<h4>Measured</h4>" + _tbl(head, body) + '<h4 class="est">Estimates: base figure, then low to high</h4>' + est


def section(hd, months_shown=18):
    """HTML for the section, or "" when there is no history data."""
    if not hd:
        return ""
    if hd.get("_error"):
        return '<section class="hist"><p class="mut">The history section could not be shown: %s.</p></section>' % RN.e(hd["_error"])
    if not hd.get("monthly"):
        return ""
    a = hd["about"]
    es = a["estimate_settings"]
    o = ['<section class="hist"><h2>%s</h2>' % RN.e(title(hd))]
    for nt in a.get("notices") or []:
        o.append('<div class="warn">%s</div>' % RN.e(nt))
    o.append('<p class="mut">The time before the first weekly report. Measured figures come from git and GitHub. Estimates use assumed work rates and are shown to two significant digits, '
             "as a base figure with the low to high range; none of them is a measurement and they do not compare with the weekly figures above. "
             "&quot;not available&quot; means no data, never zero. Money is in US dollars, thousands ($k).</p>")
    o.append("<h3>By year</h3>")
    o.append(yearly_tables(hd))
    n = min(months_shown, len(hd["monthly"]))
    o.append("<h3>By month, last %d months of the period</h3>" % n)
    o.append(monthly_tables(hd, n))
    gap = " / ".join(str(es["sessions_gap_min"][k]) for k in ("low", "base", "high"))
    lead = " / ".join(str(es["sessions_lead_in_min"][k]) for k in ("low", "base", "high"))
    bulk_n = sum(r["est_equivalent_commits_bulk_excluded"] or 0 for r in hd["monthly"])
    lov = ", ".join(g["label"] for g in (a.get("bot_authors") or {}).get("configured", [])) or "AI app-builder"
    items = [
        "Estimates rest on assumptions in the settings file, not on measurements. Hands-on hours join commit and chat times at most %s minutes apart (low / base / high) and add %s minutes before the first one. "
        "Equivalent hours turn added lines into hours at fixed rates; commits adding more than %s lines are treated as imports and left out (%d in the period)." % (gap, lead, format(es["bulk_commit_added_lines"], ","), bulk_n),
        "Commits and lines count every author in the owner's own repositories, %s and other bots included, and only the owner in shared repositories. %s commits are shown on their own; the low hands-on estimate leaves them out, base and high keep them." % (lov, lov),
        "Lines written are counted per commit and dated when the work was written. Lines landed are dated when they reached the main branch, as in the weekly report. They differ because a branch lands in one step; written also counts rework inside a branch.",
        "Git shows only work that reached a default branch of a repository in scope. The GitHub contribution counts, where available, show how much sits outside.",
        "Copilot requests are weighted by model and leave out included models; they are not prompts. Billing data starts in %s; earlier months are not available, not zero." % (month_name(a["first_month_with_billing_data"]) if a.get("first_month_with_billing_data") else "(none stored yet)"),
    ]
    marks = []
    if a.get("recorded_billing_months"):
        marks.append("\u2020 recorded by hand from output seen elsewhere (an API answer for the month would win)")
    if any(r.get("copilot_whole_month_figure") for r in hd["monthly"]):
        marks.append("\u2021 the whole month, because no daily figures are stored for the part after the period")
    if any(r.get("copilot_zero_caveat") for r in hd["monthly"]):
        marks.append("* the API reported zero; the billing report may have changed, so this does not prove nothing was used")
    if marks:
        items.append("Marks in the Copilot column: " + "; ".join(marks) + ".")
    if a.get("placeholder_commits"):
        items.append("%d commit(s) carry a placeholder date and are left out of dated figures." % a["placeholder_commits"])
    de = a.get("stock_duplicate_effect") or {}
    if de.get("difference"):
        items.append("Lines at the end are summed over repositories; %s of them are copies of the same file content in another repository." % format(de["difference"], ","))
    o.append("<h3>Limits of the history</h3><ul>")
    for t in items[:8]:
        o.append("<li>%s</li>" % RN.e(t))
    o.append("</ul></section>")
    return "".join(o)
