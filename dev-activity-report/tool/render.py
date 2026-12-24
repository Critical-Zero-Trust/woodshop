"""One self-contained HTML page per week. Inline CSS and SVG only: no scripts, fonts, images or network requests."""
import datetime as dt
import html
import math
import os
import sys

import settings as ST
import weeks as W

NA = "not available"


def e(x):
    return html.escape(str(x), quote=True)


def hrs(v, d=1):
    return NA if v is None else ("%.*f h" % (d, v))


def usd_k(v):
    """USD in thousands, three significant digits, always with the suffix k: 450000 -> $450k, 1089018 -> $1,089k,
    1834.8 -> $1.83k, 127.94 -> $0.128k, 8.99 -> $0.00899k. The one helper for every dollar amount on the page."""
    if v is None:
        return NA
    x = v / 1000.0
    if x == 0:
        return "$0k"
    ax = abs(x)
    if ax >= 100:
        s = format(int(round(x)), ",d")
    else:
        digits = max(0, 2 - int(math.floor(math.log10(ax))))
        s = "%.*f" % (digits, x)
        if "." in s:
            s = s.rstrip("0").rstrip(".")
    return "$%sk" % s


def usd_k_range(lo, hi):
    if lo is None or hi is None:
        return NA
    return "%s to %s" % (usd_k(lo), usd_k(hi))


def num(v, d=0):
    return NA if v is None else format(v, ",.%df" % d)


def pct(v, d=0):
    return NA if v is None else ("%.*f%%" % (d, v * 100))


def class_split(c):
    if not c:
        return "split by class not available"
    return "code %s, test %s, config %s" % (format(c["code"], ",d"), format(c["test"], ",d"), format(c["config"], ",d"))


def signed(v):
    return NA if v is None else ("+" if v >= 0 else "-") + format(abs(v), ",.0f")


def chg(v):
    if v is None:
        return "n/a"
    return ("+" if v >= 0 else "") + "%.0f%%" % (v * 100)


CSS = """
:root{--bg:#fff;--fg:#1b1f24;--mut:#5b6573;--card:#f3f5f8;--line:#d5dae1;--acc:#2457c5;--acc2:#8aa9e6;--ok:#17703a;--bad:#a8261c}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#14171c;--fg:#e6e9ee;--mut:#9aa4b2;--card:#1d222a;--line:#323a46;--acc:#7ea4f2;--acc2:#3a527f;--ok:#58c27d;--bad:#ff8a80}}
:root[data-theme=dark]{--bg:#14171c;--fg:#e6e9ee;--mut:#9aa4b2;--card:#1d222a;--line:#323a46;--acc:#7ea4f2;--acc2:#3a527f;--ok:#58c27d;--bad:#ff8a80}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif}
main{max-width:1100px;margin:0 auto;padding:16px}
h1{font-size:1.5rem;margin:.2em 0}h2{font-size:1.2rem;margin:1.8em 0 .5em;border-bottom:1px solid var(--line);padding-bottom:.2em}
p,li{overflow-wrap:anywhere}.mut{color:var(--mut);font-size:.9rem}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}
.tile{background:var(--card);border-radius:8px;padding:10px 12px;min-width:0}
.tile .v{font-size:1.35rem;font-weight:650;overflow-wrap:anywhere}.tile .l{font-size:.85rem;color:var(--mut)}
.scroll{overflow-x:auto;max-width:100%;-webkit-overflow-scrolling:touch}
table.trend th:first-child,table.trend td:first-child{text-align:right}
table.trend th.m,table.trend td.m{text-align:left;white-space:nowrap}
table.trend th,table.trend td{white-space:nowrap}
table.trend th small{display:block;font-weight:400}
table.prov th,table.prov td{text-align:left}
@media (max-width:600px){table.trend th,table.trend td{padding:4px 3px;font-size:.78rem}}
table{border-collapse:collapse;width:100%;font-size:.92rem}
th,td{padding:5px 6px;border-bottom:1px solid var(--line);text-align:right;vertical-align:top}
th:first-child,td:first-child{text-align:left}
th{color:var(--mut);font-weight:600}
tr.total td{font-weight:700;border-top:2px solid var(--line)}
.bars{display:grid;grid-template-columns:minmax(70px,max-content) 1fr minmax(60px,max-content);gap:4px 8px;align-items:center}
.bars .n{min-width:0;overflow-wrap:anywhere;font-size:.9rem}.bars .t{text-align:right;font-size:.9rem;white-space:nowrap}
.bar{height:14px;background:var(--card);border-radius:3px;position:relative;min-width:0}
.bar i{display:block;height:100%;background:var(--acc);border-radius:3px}
.bar b{position:absolute;top:0;left:0;height:100%;background:var(--acc2);border-radius:3px;opacity:.7}
.ok{color:var(--ok);font-weight:600}.bad{color:var(--bad);font-weight:600}
.warn{background:var(--card);border-left:4px solid var(--bad);padding:6px 10px;margin:8px 0}
svg.spark{width:90px;height:22px;vertical-align:middle}
svg.spark polyline{fill:none;stroke:var(--acc);stroke-width:2}
"""


def bars(items, unit_fmt, maxv=None, ranges=None):
    """items: list of (label, value). ranges: optional dict label -> (low, high) shown as lighter bar behind."""
    if not items:
        return '<p class="mut">No activity.</p>'
    top = maxv or max([v for _, v in items] + [r[1] for r in (ranges or {}).values()] + [1e-9])
    out = ['<div class="bars">']
    for label, v in items:
        w = max(0.0, min(100.0, 100.0 * v / top))
        back = ""
        if ranges and label in ranges:
            hi = max(0.0, min(100.0, 100.0 * ranges[label][1] / top))
            back = '<b style="width:%.1f%%"></b>' % hi
        out.append('<div class="n">%s</div><div class="bar">%s<i style="width:%.1f%%"></i></div><div class="t">%s</div>'
                   % (e(label), back, w, e(unit_fmt(v))))
    out.append("</div>")
    return "".join(out)


def spark(vals):
    pts = [v for v in vals if v is not None]
    if len(pts) < 2:
        return ""
    lo, hi = min(pts), max(pts)
    span = (hi - lo) or 1.0
    n = len(vals)
    coords = []
    for i, v in enumerate(vals):
        if v is None:
            continue
        x = 3 + (84.0 * i / max(n - 1, 1))
        y = 19 - 16.0 * (v - lo) / span
        coords.append("%.1f,%.1f" % (x, y))
    return '<svg class="spark" viewBox="0 0 90 22" role="img" aria-label="trend"><polyline points="%s"/></svg>' % " ".join(coords)


def fmt_unit(unit, v):
    if v is None:
        return "n/a"
    if unit == "h":
        return format(v, ",.1f")
    if unit == "usd":
        return usd_k(v)
    return format(v, ",.0f")


def sig2(v):
    """Two significant digits, with thousands separators."""
    if v is None:
        return NA
    if v == 0:
        return "0"
    x = float("%.2g" % v)
    return format(int(round(x)), ",") if abs(x) >= 100 else ("%g" % x)


def rng2(lo, hi, prefix="", suffix=""):
    if lo is None or hi is None:
        return NA
    return "%s%s to %s%s%s" % (prefix, sig2(lo), prefix, sig2(hi), suffix)


GH_WORDS = {"missing": "the gh command was not found", "auth": "GitHub sign-in failed", "network": "the network failed",
            "rate limit": "GitHub rate limit", "other": "an unexpected error", "skipped": "skipped by request"}


def target_cell(val, ok, text):
    if val is None:
        return '<td>no data</td><td>%s</td><td class="mut">no data</td>' % e(text)
    cls = "ok" if ok else "bad"
    return '<td>%s</td><td>%s</td><td class="%s">%s</td>' % (e(val), e(text), cls, "met" if ok else "not met")


def day(d, year=True):
    return "%s %d%s" % (("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")[d.month - 1], d.day, ", %d" % d.year if year else "")


def week_days(label):
    """The Monday and Sunday of a calendar week, in words."""
    a = W.week_monday(label)
    b = a + dt.timedelta(days=6)
    return "%s to %s" % (day(a, a.year != b.year), day(b))


def default_first_week():
    return ST.load()["week_numbering"]["first_week"]


def note(w, key, field="text"):
    """A note from the owner's settings (code_repos.notes): as stored with the week, or else as it is now. Empty when there is none."""
    for notes in (w.get("page_notes") or {}, (ST.load().get("code_repos") or {}).get("notes") or {}):
        if (notes.get(key) or {}).get(field):
            return notes[key][field]
    return ""


def transcript_sources(w, public):
    return "this computer" if public else note(w, "sources") or "this computer"


def trend_notes(tr, notes=None, first_week=None):
    first_week = first_week or default_first_week()
    first, last, n = tr.get("all_time_from"), tr.get("all_time_to"), tr.get("all_time_weeks")
    t = ""
    if first and last:
        a, b = W.week_number(first, first_week), W.week_number(last, first_week)
        t = ("All time in this table covers weeks %d to %d (%s to %s, %d weeks with data), because Claude transcripts start in week %d.%s "
             % (a, b, day(W.week_monday(first)), day(W.week_monday(last) + dt.timedelta(days=6)), n, a,
                " Weeks 1 to %d are in the month-by-month table." % (a - 1) if a > 1 else ""))
    t += ("Measures that are flows are added over those weeks. Total lines of code is a level at the end of a week, so its all-time figure is the latest value, never a sum. "
          "Average, last 4 weeks is the reported week and the three before it. A week with no data for a measure is left out of that measure's figures; ratios, where shown, are added numerator over added denominator, never an average of ratios.")
    few4 = ["%s (%d of 4 weeks)" % (r["name"], r["avg_last4_weeks"]) for r in tr["rows"] if r.get("avg_last4_weeks", 4) < 4]
    if few4:
        t += " Average, last 4 weeks covers fewer than 4 weeks for: " + "; ".join(few4) + "."
    short = ["%s (%d of %d weeks)" % (r["name"], r["all_time_weeks"], n) for r in tr["rows"] if r["kind"] != "stock" and r["all_time_weeks"] < (n or 0)]
    if short:
        t += " Fewer weeks than the total: " + "; ".join(short) + "."
    o = '<p class="mut">%s</p>' % e(t)
    imp = (notes or {}).get("imports")
    if imp and imp["text"]:
        o += '<p class="mut">%s%s</p>' % (e(imp["text"]), " (as of %s)" % e(imp["as_of"]) if imp.get("as_of") else "")
    return o


def _quiet(r):
    """True when the repository is readable and nothing changed in the week."""
    if r.get("lines") is None or r.get("issues_created") is None or "stale" in (r.get("git_status"), r.get("issues_status")) or r.get("gone"):
        return False
    ln = r["lines"][r["basis"]]
    return (ln["touched"] == 0 and ln["deleted"] == 0 and r["loc_end"] == r["loc_start"]
            and r["issues_created"][r["basis"]] == 0 and r["issues_closed"][r["basis"]] == 0)


def _cell(v):
    return NA if v is None else format(v, ",.0f")


CODE_DEFS = ("A line is a non-blank physical line. A code file is one the file classes call code, test or config (documents, excluded and unclassified files are not code). "
             "Lines come from each repository's default branch, first-parent history, each commit compared with its first parent, dated by commit date in %s time, so work counts when it reaches the default branch. "
             "Touched = lines added, including the new side of changed lines. Deleted = lines removed and not replaced. Total lines of code = non-blank lines in all code files at the end of the week. "
             "Issues are real issues, not pull requests, counted by the day they were created or closed. In shared repositories (marked shared) only your commits and your issues count, but the total lines of code is the whole repository.")


def code_section(code, tz_name="UTC"):
    o = ["<h2>Code and issues by repository</h2>"]
    if not code:
        o.append('<p class="mut">Code and issue data: %s for this week.</p>' % NA)
        return o
    rows = code["repos"]
    tot = code["totals"]
    shown = [r for r in rows if not _quiet(r)]
    quiet = [r for r in rows if _quiet(r)]
    o.append('<div class="scroll"><table><tr><th>Repository</th><th>Group</th><th>Issues created</th><th>Issues closed</th><th>Lines touched</th><th>Lines deleted</th><th>Total lines of code</th><th>Change in total</th></tr>')
    for r in shown:
        stale = [d for st, d in ((r.get("git_status"), r.get("git_as_of")), (r.get("issues_status"), r.get("issues_as_of"))) if st == "stale"]
        name = (r["repo"].split("/")[1] + (" (shared)" if r["shared"] else "")
                + (" (stale, as of %s)" % (stale[0] or "an earlier run") if stale else "") + (" (no longer listed)" if r.get("gone") else ""))
        ic = None if r.get("issues_created") is None else r["issues_created"][r["basis"]]
        ix = None if r.get("issues_closed") is None else r["issues_closed"][r["basis"]]
        if r.get("lines") is None:
            lt = ld = loc = ch = None
        else:
            ln = r["lines"][r["basis"]]
            lt, ld, loc, ch = ln["touched"], ln["deleted"], r["loc_end"], r["loc_end"] - r["loc_start"]
        flag = " (check)" if r.get("residual") else ""
        o.append("<tr><td>%s%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            e(name), e(flag), e(r["group"]), _cell(ic), _cell(ix), _cell(lt), _cell(ld), _cell(loc), "" if ch is None else e(signed(ch))))
    if quiet:
        qloc = sum(r["loc_end"] for r in quiet)
        o.append('<tr><td colspan="6" style="text-align:left">No change this week (%d repositories): %s</td><td>%s</td><td>+0</td></tr>'
                 % (len(quiet), e(", ".join(r["repo"].split("/")[1] for r in quiet)), _cell(qloc)))
    o.append('<tr class="total"><td>Total%s</td><td></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr></table></div>' % (
        " (partial)" if tot.get("partial") else "", _cell(tot["issues_created"]), _cell(tot["issues_closed"]), _cell(tot["lines_touched"]),
        _cell(tot["lines_deleted"]), _cell(tot["loc_total"]), NA if tot["loc_change"] is None else e(signed(tot["loc_change"]))))
    if tot.get("loc_by_class"):
        o[-1] = o[-1][:-len("</table></div>")] + '<tr><td colspan="6" style="text-align:left">Total lines of code by class</td><td colspan="2">%s</td></tr></table></div>' % e(class_split(tot["loc_by_class"]))
    bad = tot.get("residual_repos") or []
    if bad:
        o.append('<div class="warn">Built-in check failed for %s: the change in total lines of code is not lines added minus lines removed (all authors).</div>'
                 % e(", ".join(b.split("/")[1] for b in bad)))
    else:
        o.append('<p class="mut">Built-in check passed in every repository: the change in total lines of code equals lines added minus lines removed, over all authors.</p>')
    o.append('<p class="mut">%s</p>' % e(CODE_DEFS % tz_name))
    return o


def provenance(w, tr, first_week, public=False):
    src = transcript_sources(w, public)
    """Where each figure comes from and how it is calculated: one row per group of figures."""
    gh = w.get("github") or {}
    start = W.week_number(tr["all_time_from"], first_week) if tr and tr.get("all_time_from") else None
    since = "week %d on" % start if start else "stored weeks"
    rows = [
        ("Hands-on hours", "Estimate", "Claude Code transcripts on " + src, "Typing, reading and overhead time before each thing you did, overlaps counted once", since),
        ("Claude working hours", "Measured", "The same transcripts", "Time between records while Claude was working, each gap at most 10 minutes; several threads add up", since),
        ("Equivalent hours and cost", "Estimate", "Merged pull requests, counted tool use, GSA rate list", "Added lines and tasks, times assumed work rates, times GSA rates", since),
        ("List-price cost", "Calculated", "Token counts in the transcripts", "Tokens times public API prices; not a bill", since),
        ("Pull requests", "Measured", "GitHub search for your login", "Counted on the day they merged", "week 1 on, by month"),
        ("Issues", "Measured", "GitHub issue list of every repository in scope", "Counted on the day created or closed; shared repositories count yours only", "week 1 on, by month"),
        ("Commits and lines of code", "Measured", "Git history of a copy of every repository in scope", "Non-blank lines in code, test and config files on the default branch", "week 1 on, by month"),
        ("Copilot use", "Measured", "GitHub billing reports", "Requests, or credits from June 2026, with their list value", "months GitHub still keeps, plus saved answers"),
        ("Hours and cost before week %s" % (start or "one with data"), "Estimate", "Commit times and line counts", "Commits close together form a work session; added lines times assumed work rates", "week 1 to %s" % (start - 1 if start else "the first stored week")),
    ]
    if public:
        rows = [("Equivalent hours", "Estimate", "Merged pull requests, counted tool use", "Added lines and tasks, times assumed work rates", since) if r[0].startswith("Equivalent")
                else ("Hands-on hours before week %s" % (start or "one with data"), "Estimate", "Commit times", "Commits close together form a work session", r[4]) if r[0].startswith("Hours and cost")
                else r for r in rows if r[0] != "Copilot use" and not (start == 1 and r[0].startswith("Hours and cost"))]
    o = ["<h2>How the data was obtained and calculated</h2>"]
    o.append('<p>%s Week 1 is %s, the calendar week of the first coding activity found in the repositories. '
             "Every calendar week after it counts, with or without activity, so a week keeps its number for good. This report is week %d, calendar week %s in the data files.</p>"
             % ("Weeks are whole calendar weeks." if public else "Weeks run Monday to Sunday, %s time." % e(w["timezone"]), e(week_days(first_week)), W.week_number(w["week"], first_week), e(w["week"])))
    o.append('<div class="scroll"><table class="prov"><tr><th>Figures</th><th>Kind</th><th>Obtained from</th><th>Calculated as</th><th>Covers</th></tr>')
    for r in rows:
        o.append("<tr>%s</tr>" % "".join("<td>%s</td>" % e(c) for c in r))
    o.append("</table></div>")
    if public:
        o.append('<p class="mut">For this report: %s transcript files read. Prices and work rates are in the settings file of the scripts. The underlying data is not published. '
                 "Measured figures are counted from records. Estimates depend on assumed rates and are shown with a range.</p>"
                 % num(w.get("files_scanned")))
        return "".join(o)
    o.append('<p class="mut">For this report: %s transcript files read; GitHub data fetched %s; GSA rates of %s. Prices, work rates and repositories in scope are in config.json; '
             "the saved data and the full method are in the same folder of the repository. Measured figures are counted from records. Estimates depend on assumed rates and are shown with a range.</p>"
             % (num(w.get("files_scanned")), e(gh.get("fetched") or w.get("generated", NA)), e(w.get("rates_fetched") or NA)))
    return "".join(o)


def hands_by_day(hands):
    o = ["<h2>Hands-on time by day</h2>"]
    days = sorted(hands["by_day"].items())
    o.append(bars([(d[5:], v["base"]) for d, v in days], lambda v: "%.1f h" % v,
                  ranges={d[5:]: (v["low"], v["high"]) for d, v in days}))
    o.append('<p class="mut">Dark bar: best estimate. Light bar behind it: the high estimate. Total %s (low %s, high %s). Time overlapping across sessions is counted once.</p>'
             % (hrs(hands["base"]), hrs(hands["low"]), hrs(hands["high"])))
    sh = hands.get("shares") or {}
    if sh.get("typing") is not None:
        o.append('<p class="mut">Of the best estimate, about %s is assumed typing, %s assumed reading of what Claude wrote, and %s fixed overhead per action. Typing time is never longer than the time since your previous action.</p>'
                 % (pct(sh["typing"]), pct(sh["reading"]), pct(sh["overhead"])))
    if hands["by_project"]:
        o.append("<p><strong>By project (best estimate)</strong></p>")
        o.append(bars(list(hands["by_project"].items())[:8], lambda v: "%.1f h" % v))
    return o


def labor_section(eq, gh, first_week, w):
    o = []
    o.append("<h2>What the same output would cost from people (GSA labor categories)</h2>")
    o.append('<div class="scroll"><table><tr><th>Labor category</th><th>Based on</th><th>Hours low</th><th>Hours best</th><th>Hours high</th><th>Rate per hour (median, $k)</th><th>Cost low ($k)</th><th>Cost best ($k)</th><th>Cost high ($k)</th></tr>')
    for r in eq["rows"]:
        dv = r["driver_value"]
        if dv is None:
            based = NA
        elif r["unit"].endswith("per hour"):
            based = "%s %s" % (num(dv), r["unit"].replace(" per hour", ""))
        else:
            based = "%s items" % num(dv)
        rate = r["rate"]
        h = r["hours"]
        c = r["cost"]
        o.append("<tr><td>%s</td><td>%s</td>" % (e(r["title"]), e(based)))
        if h is None:
            o.append('<td colspan="3" class="mut">%s</td>' % NA)
        else:
            o.append("<td>%s</td><td>%s</td><td>%s</td>" % (num(h["low"], 1), num(h["base"], 1), num(h["high"], 1)))
        o.append("<td>%s</td>" % (usd_k(rate["p50"]) if rate else NA))
        if c is None:
            o.append('<td colspan="3" class="mut">%s</td>' % NA)
        else:
            o.append("<td>%s</td><td>%s</td><td>%s</td>" % (usd_k(c["low"]), usd_k(c["base"]), usd_k(c["high"])))
        o.append("</tr>")
    th, tc = eq["total_hours"], eq["total_cost"]
    o.append('<tr class="total"><td>Total%s</td><td></td><td>%s</td><td>%s</td><td>%s</td><td></td><td>%s</td><td>%s</td><td>%s</td></tr>'
             % (" (partial)" if eq["partial"] else "", num(th["low"], 1), num(th["base"], 1), num(th["high"], 1),
                usd_k(tc["low"]), usd_k(tc["base"]), usd_k(tc["high"])))
    fl = eq.get("floor") or {}
    o.append('<tr><td>Floor: if a person only matched Claude\'s active time</td><td>%s active hours</td><td colspan="2"></td><td></td><td>%s</td><td></td><td>%s</td><td></td></tr></table></div>'
             % (num(fl.get("hours"), 1), usd_k(fl["rate"]) if fl.get("rate") else NA, usd_k(fl.get("cost")) if fl.get("cost") else NA))
    o.append('<p class="mut">The floor row is Claude\'s active hours times the hours-weighted GSA median rate shown. It is the least a person would need to spend to keep pace, not what the output is worth.</p>')
    o.append('<p class="mut">These rates are fully loaded contract ceiling rates from the federal GSA price list. The result is an estimate of what replacing this output with hired people would cost, at work rates that are assumptions. It is not a salary and it is not money saved.</p>')
    o.append('<p class="mut">The pull-request line counts in this table (GitHub additions in merged pull requests by you, blank lines included, a 1,500-line cap per file) are a different count from the code lines in the next section (non-blank lines on default branches, all work that reached them, no cap, deletions measured separately), so the two do not match.</p>')
    o.append('<p class="mut">Moved or extracted code and blank lines are counted as new work.%s</p>' % e(note(w, "equivalent_check")))
    if gh:
        o.append('<p class="mut">Lines not counted: %s in excluded files (lock files, logs, text, HTML, generated, data, evidence and build records, JSON and similar), %s above the 1,500-line limit per file, %s in file types with no category. Deleted lines are never counted. Documentation lines are valued at %s words each.</p>'
                 % (num(gh["excluded_lines"]), num(gh["capped_lines"]), num(gh["unclassified_lines"]), "14.8"))
        if gh.get("top_prs"):
            o.append("<p><strong>The five pull requests with the most credited hours</strong></p>")
            o.append('<div class="scroll"><table><tr><th>Pull request</th><th>Title</th><th>Hours (best)</th><th>Share of line-based hours</th></tr>')
            for p in gh["top_prs"]:
                o.append("<tr><td>%s #%s</td><td style=\"text-align:left\">%s</td><td>%s</td><td>%s</td></tr>" % (
                    e(p["repo"].split("/")[-1]), e(p["number"]), e(p["title"]), num(p["hours"], 0), pct(p["share_of_line_hours"])))
            o.append("</table></div>")
    return o


def render_week(w, tr, hist=None, hist_months=18, first_week=None, public=False):
    """public: leave out the sections and details that public_page.py promises never to show. Use public_page.build, not this flag alone."""
    first_week = first_week or default_first_week()
    number = W.week_number(w["week"], first_week)
    if public:
        tr = dict(tr, rows=[r for r in tr["rows"] if not r["name"].startswith("Equivalent cost")])
    hands, cyc, uc, tl = w["hands_on"], w["cycle"], w["usage"], w["tools"]
    eq, eff, ef, tg = w["equivalent"], w["efficiency"], w["effectiveness"], w["targets"]
    gh = w.get("github")
    import render_history as RH  # imported here: render_history imports this module
    import render_chart as RC
    import render_timeline as RT
    o = []
    o.append("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">")
    o.append("<meta name=\"color-scheme\" content=\"light dark\"><title>Development Activity Report, week %d</title>%s<style>%s</style></head><body><main>" % (number, "" if public else "<meta name=\"claude:search\" content=\"Weekly development activity report: hands-on hours, Claude working hours, equivalent human hours and cost by GSA labor category, efficiency, effectiveness and an eight-week trend.\">", CSS + ((RH.HIST_CSS + RT.CSS + RC.CSS + (RC.NO_JUMP if public else "")) if hist else "")))
    o.append("<h1>Development Activity Report, week %d</h1>" % number)
    if public:
        o.append('<p class="mut">%s. Week 1 is %s, the week of the first coding activity.</p>' % (e(week_days(w["week"])), e(week_days(first_week))))
    else:
        o.append('<p class="mut">%s, Monday to Sunday, %s time (%.0f hours long). Week 1 is %s, the week of the first coding activity. Generated %s.</p>' % (
        e(week_days(w["week"])), e(w["timezone"]), w["week_hours"], e(week_days(first_week)), e(w.get("generated", ""))))
    act = ((hist or {}).get("about") or {}).get("first_activity")
    if act and act["week"] != first_week:
        o.append('<div class="warn">Week numbers may be wrong: week 1 is set to %s, but the earliest commit found is from %s. The numbers were not changed.</div>'
                 % (e(week_days(first_week)), e(act["day"])))
    for wmsg in w.get("warnings", []):
        o.append('<div class="warn">%s</div>' % e(wmsg))
    if w.get("files_unreadable"):
        o.append('<div class="warn">%d transcript file(s) could not be read. Numbers may be too low.</div>' % w["files_unreadable"])
    if w.get("bad_lines"):
        o.append('<div class="warn">%d transcript line(s) could not be parsed and were skipped.</div>' % w["bad_lines"])
    if gh is None:
        cat = w.get("github_error")
        o.append('<div class="warn">GitHub data: %s%s. Pull-request numbers and the code-based effort rows are left out.</div>'
                 % (NA, (" (" + e(GH_WORDS.get(cat, "an unexpected error")) + ")") if cat else ""))
    elif gh.get("stale"):
        o.append('<div class="warn">GitHub could not be refreshed (%s). Pull-request data is from %s.</div>'
                 % (e(GH_WORDS.get(w.get("github_error"), "an unexpected error")), e(gh.get("stale_since") or "an earlier run")))
    eqh = None if eq["partial"] else eq["total_hours"]
    eqc = None if eq["partial"] else eq["total_cost"]
    tiles = [
        ("Hands-on time", "about %s h" % sig2(hands["base"]), "range %s h; estimate at assumed typing and reading speeds" % rng2(hands["low"], hands["high"])),
        ("Claude working time", "%s h" % sig2(cyc["total_h"]), "of which waiting or polling: %s h; active %s h" % (sig2(cyc["polling_h"]), sig2(cyc["active_h"]))),
        ("Equivalent human hours", NA if eqh is None else "about %s h" % sig2(eqh["base"]),
         "range %s h. Estimate at assumed work rates" % (NA if eqh is None else rng2(eqh["low"], eqh["high"]))),
        ("Equivalent cost", NA if eqc is None else "about %s" % usd_k(eqc["base"]),
         "range %s. Estimate at assumed work rates, GSA ceiling rates" % (NA if eqc is None else usd_k_range(eqc["low"], eqc["high"]))),
        ("List-price cost", "about %s" % usd_k(uc["list_price_cost"]), "API prices, not a bill" + note(w, "list_price_check", "tile")),
        ("Merged pull requests", num(ef["merged_prs"]), "on GitHub"),
        ("Issues created", num(ef.get("issues_created")), "all repositories; shared ones count yours only"),
        ("Issues closed", num(ef.get("issues_closed")), "all repositories; shared ones count yours only"),
        ("Code lines touched", num(ef.get("lines_touched")), "added or changed, in default branches"),
        ("Code lines deleted", num(ef.get("lines_deleted")), "removed and not replaced"),
        ("Total lines of code", num(ef.get("loc_total")), (("%s this week; %s" % (signed(ef.get("loc_change")), class_split(ef.get("loc_by_class")))) if ef.get("loc_change") is not None else NA)),
    ]
    if public:
        tiles = [t for t in tiles if t[0] != "Equivalent cost"]
    o.append('<h2>This week at a glance</h2><div class="tiles">')
    for l, v, sub in tiles:
        o.append('<div class="tile"><div class="v">%s</div><div class="l">%s</div><div class="l">%s</div></div>' % (e(v), e(l), e(sub)))
    o.append("</div>")
    # trend
    o.append("<h2>Trend, last 8 weeks</h2>")
    o.append('<p class="mut">USD in thousands ($k) everywhere on this page.</p>')
    if tr and len(tr["weeks"]) > 1:
        o.append('<div class="scroll"><table class="trend"><tr><th>All time</th><th>Average, last 4 weeks</th><th class="m">Measure</th>')
        for l in tr["weeks"]:
            o.append("<th>Wk %d<small>%s</small></th>" % (W.week_number(l, first_week), e(day(W.week_monday(l), False))))
        o.append("<th>Shape</th><th>vs last week</th><th>vs prior 4-week average</th></tr>")
        for r in tr["rows"]:
            o.append("<tr><td>%s</td><td>%s</td><td class=\"m\">%s</td>" % (e(fmt_unit(r["unit"], r["all_time"])), e(fmt_unit(r["unit"], r["avg_last4"])), e(r["name"])))
            for v in r["values"]:
                o.append("<td>%s</td>" % e(fmt_unit(r["unit"], v)))
            o.append("<td>%s</td><td>%s</td><td>%s</td></tr>" % (spark(r["values"]), e(chg(r["vs_previous"])), e(chg(r["vs_4wk_avg"]))))
        o.append("</table></div>")
        o.append(trend_notes(tr, {"imports": {"text": note(w, "imports", "public_text")}} if public else w.get("page_notes"), first_week))
    else:
        o.append('<p class="mut">Only one stored week so far. Run the backfill to fill this in.</p>')
    o.append(RT.public_section(hist, first_week) if public else RT.section(hist, first_week))
    if not public:
        o.extend(hands_by_day(hands))
    # cycle by project
    o.append("<h2>Claude working time%s</h2>" % (" in week %d" % number if public else " by project"))
    o.append('<p>%s in total (%s active, %s waiting or polling): %s from the main sessions and %s from helper agents. The clock was running for %s, with an average of %.1f threads at once; the most at once was %d, and the busiest hour averaged %.1f.</p>'
             % (hrs(cyc["total_h"]), hrs(cyc["active_h"]), hrs(cyc["polling_h"]), hrs(cyc["top_level_h"]), hrs(cyc["subagent_h"]),
                hrs(cyc["wall_clock_h"]), cyc["avg_concurrency"], cyc["peak_concurrency"], cyc["peak_sustained"]))
    if not public:
        o.append(bars(list(cyc["by_project"].items())[:12], lambda v: "%.1f h" % v))
    o.append("<p><strong>By model</strong></p>")
    o.append(bars(list(cyc["by_model"].items())[:8], lambda v: "%.1f h" % v))
    o.append('<p class="mut">Waiting-style work (sleep, monitor, wake-up calls): %s, included above. Time a session spent waiting for a helper agent it had started, not counted above: %s.</p>'
             % (hrs(cyc["polling_h"]), hrs(cyc["waiting_on_subagent_h"])))
    if not public:
        o.extend(labor_section(eq, gh, first_week, w))
    if not public:
        o.extend(code_section(w.get("code"), w.get("timezone", "UTC")))
    # efficiency
    o.append("<h2>Efficiency</h2>")
    rng = eff.get("equivalent_per_hands_on_range")
    crng = eff.get("cost_per_equivalent_hour_range")
    rows = [
        ("Active Claude hours per hands-on hour", NA if eff["active_per_hands_on"] is None else sig2(eff["active_per_hands_on"])),
        ("Equivalent human hours per hands-on hour (low to high)", NA if rng is None else rng2(rng[0], rng[1])),
        ("List-price cost for the week", "about " + usd_k(eff["list_price_cost"])),
        ("List-price cost per merged pull request", usd_k(eff["cost_per_merged_pr"])),
        ("List-price cost per active Claude hour", usd_k(eff["cost_per_active_hour"])),
        ("List-price cost per equivalent human hour (low to high)", NA if crng is None else usd_k_range(crng[0], crng[1])),
        ("Share of input served from cache", pct(eff["cache_read_share_of_input"], 1)),
        ("Code lines touched per hands-on hour", NA if eff.get("lines_touched_per_hands_on_hour") is None else sig2(eff["lines_touched_per_hands_on_hour"])),
        ("List-price cost per 1,000 code lines touched", usd_k(eff.get("list_price_per_1000_lines_touched"))),
        ("Issues closed per hands-on hour", NA if eff.get("issues_closed_per_hands_on_hour") is None else sig2(eff["issues_closed_per_hands_on_hour"])),
    ]
    o.append('<div class="scroll"><table>')
    for l, v in rows:
        o.append("<tr><td>%s</td><td>%s</td></tr>" % (e(l), e(v)))
    o.append("</table></div>")
    o.append("<p><strong>By model</strong></p>")
    o.append('<div class="scroll"><table><tr><th>Model</th><th>List-price cost ($k)</th><th>Share</th><th>Active hours</th><th>Cost per active hour</th></tr>')
    for m, v in eff["by_model"].items():
        o.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            e(m), usd_k(v["cost"]) if v["cost"] is not None else "no price", pct(v["share_of_cost"]), hrs(v["active_h"]), usd_k(v["cost_per_active_hour"])))
    o.append("</table></div>")
    # effectiveness with targets
    o.append("<h2>Effectiveness</h2>")
    o.append('<div class="scroll"><table><tr><th>Measure</th><th>This week</th><th>Target</th><th>Result</th></tr>')
    obs, hs, pc = eff["orchestrator_bash_share"], eff["haiku_share"], eff["polling_calls"]
    o.append("<tr><td>Main-session shell commands as a share of its tool calls</td>%s</tr>" % target_cell(
        None if obs is None else pct(obs), obs is not None and obs < tg["orchestrator_bash_share_max"], "under %s" % pct(tg["orchestrator_bash_share_max"])))
    o.append("<tr><td>Helper agents that were the cheap model (haiku)</td>%s</tr>" % target_cell(
        None if hs is None else pct(hs), hs is not None and hs >= tg["haiku_dispatch_share_min"], "at least %s" % pct(tg["haiku_dispatch_share_min"])))
    o.append("<tr><td>Waiting and polling calls</td>%s</tr>" % target_cell(
        None if pc is None else num(pc), pc is not None and pc < tg["polling_calls_max_per_week"], "under %d a week" % tg["polling_calls_max_per_week"]))
    o.append("</table></div>")
    o.append('<div class="scroll"><table>')
    more = [
        ("Merged pull requests", num(ef["merged_prs"])),
        ("Issues created", num(ef.get("issues_created"))),
        ("Issues closed", num(ef.get("issues_closed"))),
        ("Code lines touched (added or changed)", num(ef.get("lines_touched"))),
        ("Code lines deleted (removed, not replaced)", num(ef.get("lines_deleted"))),
        ("Total lines of code, end of week", num(ef.get("loc_total"))),
        ("Closed without merging", num(ef["closed_unmerged_prs"])),
        ("Share that merged", pct(ef["merge_rate"], 1)),
        ("Median hours from opening to merge", NA if ef["median_hours_open_to_merge"] is None else "%.1f" % ef["median_hours_open_to_merge"]),
        ("Rework share (titles starting fix, revert, hotfix)", pct(ef["rework_share"], 1)),
        ("Typed prompts", num(ef["prompts"])),
        ("Interrupts per 100 prompts", NA if ef["interrupts_per_100_prompts"] is None else "%.1f (%d)" % (ef["interrupts_per_100_prompts"], ef["interrupts"])),
        ("Permission denials per 100 prompts", NA if ef["denials_per_100_prompts"] is None else "%.1f (%d)" % (ef["denials_per_100_prompts"], ef["denials"])),
        ("Share of tool calls that failed", pct(ef["tool_error_rate"], 1)),
        ("Reviewer runs per worker run", NA if ef["critic_per_worker"] is None else "%.2f (%d to %d)" % (ef["critic_per_worker"], ef["critic_runs"], ef["worker_runs"])),
        *([] if public else [("Days with activity", num(ef["active_days"]))]),
    ]
    for l, v in more:
        o.append("<tr><td>%s</td><td>%s</td></tr>" % (e(l), e(v)))
    o.append("</table></div>")
    if hist and not public:
        try:
            if hist.get("_error"):
                raise ValueError(hist["_error"])
            o.append(RH.section(hist, hist_months))
        except Exception as ex:  # noqa: BLE001  (a history problem must never stop the weekly page)
            print("history: the history section could not be shown (%s: %s); the weekly page is written without it" % (type(ex).__name__, str(ex)[:120]), file=sys.stderr)
            o.append('<p class="mut">The history section could not be shown. Run <code>history</code> to write its data again.</p>')
    # method and limits
    o.append(provenance(w, tr, first_week, public))
    o.append("<h2>The method in detail, and its limits</h2><ul>")
    for t in [
        "Hands-on time: each typed prompt (including messages typed while Claude was busy and prompts that were only a picture), command, answer to a question, interrupt or permission refusal marks a moment. Just before each moment goes the time to type it (200 characters a minute, at most 15 minutes, and never longer than the time since your previous action in any session), the time to read what Claude last wrote (238 words a minute, at most 10 minutes) and 15 seconds of overhead. Overlapping periods from different sessions are merged, so one person is never counted twice. The high figure also fills idle gaps of up to 15 minutes. Speeds are assumed; answers typed into a question box are counted as zero typing.",
        "Claude working time: for every session and helper agent, the gap between two records counts as working unless Claude had finished its turn, was waiting for you to answer a question or approve a plan, was waiting for a helper agent it started, or the gap starts at a typed or summary record and the next record is not Claude's reply or a tool result. Each gap is capped at 10 minutes. Time with a sleep, monitor or wake-up call open is shown as waiting or polling; the rest is active time.",
        "Equivalent effort: merged pull-request lines (additions only) and counted tool use are turned into hours with fixed rates, then priced with GSA median, 25th and 75th percentile ceiling rates. Lines per hour are assumptions, not measurements. The low column uses the faster rate and the lower price; the high column the slower rate and the higher price.",
        "List-price cost: tokens from each Claude response (counted once even when it was copied into several files) times public API prices. You pay a subscription, so this is a yardstick and not a bill." + note(w, "list_price_check"),
        "Pull-request counts come from GitHub for your login only. Work in other places, unmerged work and work done outside Claude are not included.",
        "Total lines of code counts every file the file classes call code, test or config, whatever it holds. Code, test and config are shown separately in the tile and in the repository table. %s Change code_repos.exclude and file_classes in config.json to change what is counted; the figures above would then change." % note(w, "total_lines_of_code", "public_text" if public else "text"),
        "Transcripts only cover " + transcript_sources(w, public) + ". Sessions that were never saved are missing. Folder names are mapped to a short project list; anything else shows as other.",
    ]:
        o.append("<li>%s</li>" % e(t))
    o.append("</ul>")
    if not public:
        o.append('<p class="mut">Rates snapshot: %s. Prices and assumptions are in config.json.</p>' % e(w.get("rates_fetched") or NA))
    o.append("</main></body></html>")
    return "".join(o)
