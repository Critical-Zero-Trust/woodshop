"""The month-by-month table: every month from the first of the history to the last stored week, one fold-out block per year, newest first.
Pure function of history-data.json. No scripts: the blocks are <details> elements."""
import datetime as dt

import render as RN
import render_chart as RC
import render_history as RH

CSS = """
section.tl details{border-top:1px solid var(--line);padding:4px 0}
section.tl summary{cursor:pointer;padding:6px 0}
section.tl summary b{display:inline-block;min-width:3.2em}
table.tl{font-size:.82rem}
table.tl th,table.tl td{padding:4px 5px}
table.tl td:first-child{white-space:nowrap}
table.tl td i{display:block;font-style:normal;color:var(--mut);font-size:.9em;white-space:nowrap}
table.tl tr.git td.est{font-style:italic}
table.tl tr.line td{text-align:left;background:var(--card);border-top:3px solid var(--acc);border-bottom:3px solid var(--acc);font-weight:600}
"""
NONE = "\u2013"
HEAD = ("Month", "Commits", "Lines written", "Total lines of code", "Issues opened / closed", "PRs merged", "Hands-on hours", "Claude working hours",
        "Equivalent hours", "Equivalent cost", "Claude list-price cost", "Copilot use")


def n0(v):
    return NONE if v is None else format(v, ",.0f")


def rng(lo, base, hi, pre="", suf=""):
    if lo is None or base is None or hi is None:
        return NONE
    if not hi:
        return "0"
    return "%s%s%s<i>%s to %s</i>" % (pre, RN.sig2(base), suf, RN.sig2(lo), RN.sig2(hi))


def label(r):
    a, b = dt.date.fromisoformat(r["from"]), dt.date.fromisoformat(r["to"])
    name = RH.MONTHS[a.month - 1]
    whole = a.day == 1 and (b + dt.timedelta(days=1)).day == 1
    return "%s %d" % (name, a.year) if whole else "%s %d\u2013%d, %d" % (name, a.day, b.day, a.year)


def copilot(r):
    q = r["copilot_quantity"]
    if q is None:
        return NONE
    if not q:
        return "0"
    unit = {"requests": "requests, ", "credits": "credits, "}.get(r["copilot_unit"], "")
    v = r["copilot_list_value_usd_k"]
    return "%s%s<i>%s%s</i>" % (format(q, ",.0f"), "\u2021" if r["copilot_whole_month"] else "", unit,
                                NONE if v is None else "under $0.001k" if 0 < v < 0.001 else "$%.3fk" % v)


def cells(r):
    iss = NONE if r["issues_created"] is None or r["issues_closed"] is None else "%s / %s" % (n0(r["issues_created"]), n0(r["issues_closed"]))
    return [label(r), n0(r["commits"]), n0(r["lines_touched"]), n0(r["total_lines_of_code"]), iss, n0(r["prs_merged"]),
            rng(r["hands_on_low_h"], r["hands_on_base_h"], r["hands_on_high_h"]), NONE if r["claude_working_h"] is None else RN.sig2(r["claude_working_h"]),
            rng(r["equivalent_hours_low"], r["equivalent_hours_base"], r["equivalent_hours_high"]),
            rng(r["equivalent_cost_low_usd_k"], r["equivalent_cost_base_usd_k"], r["equivalent_cost_high_usd_k"], "$", "k"),
            NONE if r["claude_list_price_usd_k"] is None else RN.usd_k(r["claude_list_price_usd_k"] * 1000), copilot(r)]


def total(rows, key):
    v = [r[key] for r in rows]
    return None if any(x is None for x in v) else sum(v)


def public_section(hd, first_week):
    """The chart without the tables."""
    rows = (hd or {}).get("timeline")
    if not rows:
        return ""
    a = hd["about"]
    gap = a["estimate_settings"]["sessions_gap_min"]
    bots = ", ".join(g["label"] for g in (a.get("bot_authors") or {}).get("configured", []))
    if not any(r.get("commits_ai_builder_bots", 1) for r in rows):  # none of their commits: do not name them
        bots = ""
    start = RH.day_name(next((r["from"] for r in rows if r["basis"] == "transcripts"), rows[-1]["to"]))
    o = ['<section class="tl"><h2>Activity over time, %s to %s</h2>' % (RH.month_name(rows[0]["month"]), RH.day_name(rows[-1]["to"]))]
    o.append('<p class="mut">Commits, lines, issues and pull requests are counted the same way over the whole period. Hands-on hours are not: before %s they are rough estimates '
             "from commit times; after it they come from Claude's transcripts. Do not read the step at that date as a change in how the owner worked.</p>" % start)
    o.append(RC.chart(rows, hd.get("weekly"), first_week, public=True))
    notes = ["Lines touched are dated here when the work was written. The trend table dates them when they reached the main branch, so its totals differ slightly.",
             "Commits and lines count every author in the owner's own repositories%s, and only the owner in shared repositories." % (", %s and other bots included" % RN.e(bots) if bots else ""),
             "The early hands-on estimate joins commits at most %s minutes apart into one work session (low / base / high)." % " / ".join(str(gap[k]) for k in ("low", "base", "high")),
             "Issues use today's issue list: one closed and later reopened moves or drops out."]
    o.append('<ul class="mut">%s</ul></section>' % "".join("<li>%s</li>" % n for n in notes))
    return "".join(o)


def section(hd, first_week=None):
    rows = (hd or {}).get("timeline")
    if not rows:
        return ""
    has_since = any(r["basis"] == "transcripts" for r in rows)
    o = ['<section class="tl"><h2>Month by month, %s to %s</h2>' % (RH.month_name(rows[0]["month"]), RH.day_name(rows[-1]["to"]))]
    o.append('<p class="mut">Commits, lines, issues and pull requests are counted the same way in every month. Hours and costs are not: before %s '
             "they are rough estimates from commit times and line counts; after it they come from Claude's transcripts and merged pull requests. "
             "Do not read the step at that line as a change in how you worked. %s means no data. Select a year to open or close it.</p>"
             % (RH.day_name(next((r["from"] for r in rows if r["basis"] == "transcripts"), rows[-1]["to"])), NONE))
    o.append(RC.chart(rows, hd.get("weekly"), first_week or RN.default_first_week()))
    years = sorted({r["month"][:4] for r in rows}, reverse=True)
    for y in years:
        rs = [r for r in rows if r["month"][:4] == y]
        o.append('<details%s><summary><b>%s</b> %s commits, %s lines written, %s pull request%s merged</summary>'
                 % (" open" if y == years[0] else "", y, n0(total(rs, "commits")), n0(total(rs, "lines_touched")), n0(total(rs, "prs_merged")), "" if total(rs, "prs_merged") == 1 else "s"))
        o.append('<div class="scroll"><table class="tl"><tr>%s</tr>' % "".join("<th>%s</th>" % h for h in HEAD))
        prev = None
        for r in reversed(rs):
            if prev == "transcripts" and r["basis"] == "git":
                o.append('<tr class="line"><td colspan="%d">Above this line: hours and costs from Claude\'s transcripts. Below it: rough estimates from git.</td></tr>' % len(HEAD))
            prev = r["basis"]
            o.append('<tr class="%s">' % r["basis"])
            for i, c in enumerate(cells(r)):
                o.append("<td%s>%s</td>" % (' class="est"' if i in (6, 8, 9) else "", c))
            o.append("</tr>")
        o.append("</table></div></details>")
    notes = ["Small print under a figure is its low to high range. Equivalent hours and cost are always estimates at assumed work rates.",
             "Lines written are dated when the work was written. The trend table dates them when they reached the main branch, so its totals differ slightly."]
    if has_since:
        notes.append("Equivalent hours and cost exist per week. A week that spans two months is divided by its number of days in each.")
        direct = [label(r) for r in rows if r["basis"] == "transcripts" and r["lines_touched"] and r["prs_merged"] == 0]
        notes.append("From that line on, equivalent hours and cost count merged pull requests, not commits.%s"
                     % (" They are far too low for %s: the work went straight to the main branch, with no pull requests." % ", ".join(direct) if direct else ""))
        notes.append("Issues use today's issue list: one closed and later reopened moves or drops out, so totals can differ slightly from the trend table.")
    if any(r["copilot_unit"] == "credits" for r in rows):
        notes.append("GitHub changed Copilot billing from requests to credits in June 2026, so compare the dollar value under the count, not the count.")
    if any(r["copilot_whole_month"] for r in rows):
        notes.append("\u2021 GitHub bills by whole month, so this figure can include days outside the row.")
    o.append('<ul class="mut">%s</ul></section>' % "".join("<li>%s</li>" % n for n in notes))
    return "".join(o)
