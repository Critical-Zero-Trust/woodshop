"""The chart above the month-by-month table: eight measures on one logarithmic scale, one point per month.
Hovering shows the values of a month. Clicking a month opens six weeks with one point per week; the legend hides and shows lines.
HTML, CSS and inline SVG only: the views are radio buttons and the legend is check boxes, so no script is needed.
Pure function of history-data.json (timeline and weekly)."""
import datetime as dt
import math

import render as RN
import render_history as RH
import weeks as W

WINDOW = 6
# key, name, light colour, dark colour. The order is the validated colour order: neighbours in it are the easiest to tell apart.
SERIES = (
    ("commits", "Commits", "#257de0", "#338ced"),
    ("lines_touched", "Lines touched", "#f47230", "#e76624"),
    ("total_lines_of_code", "Total lines of code", "#00b894", "#00a888"),
    ("issues_created", "Issues opened", "#f2a600", "#d28e05"),
    ("issues_closed", "Issues closed", "#ee7fac", "#e24d8b"),
    ("prs_merged", "PRs merged", "#008a17", "#0aac23"),
    ("hands_on_base_h", "Hands-on hours", "#6a4ce2", "#9887ef"),
    ("claude_working_h", "Claude working hours", "#ec4647", "#eb6263"),
)
HOURS = ("hands_on_base_h", "claude_working_h")
_dark = ";".join("--c%d:%s" % (i, s[3]) for i, s in enumerate(SERIES))
CSS = """
.ch{position:relative;margin:14px 0 20px;%s}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]) .ch{%s}}
:root[data-theme=dark] .ch{%s}
.ch>input{position:absolute;top:0;left:0;width:1px;height:1px;margin:0;opacity:0;pointer-events:none}
.ch .lg{display:flex;flex-wrap:wrap;gap:4px 6px;margin:0 0 8px}
.ch .lg label{cursor:pointer;padding:4px 8px;border:1px solid var(--line);border-radius:6px;font-size:.85rem}
.ch .k{display:inline-block;width:14px;height:3px;border-radius:2px;background:var(--k);margin-right:6px;vertical-align:middle}
.ch .v{display:none}
.ch>input:checked+.v{display:block}
.ch>input:focus-visible+.v{outline:2px solid var(--acc);outline-offset:4px}
.ch .hd{display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px;min-height:36px;margin-bottom:8px}
.ch .hd b{flex:1 1 240px}
.ch .hd label{cursor:pointer;padding:5px 10px;border:1px solid var(--line);border-radius:6px;background:var(--card);font-size:.85rem}
.ch .hd label:hover,.ch .lg label:hover{border-color:var(--acc)}
.ch .p{position:relative;height:380px;margin:0 8px 0 40px;border-bottom:1px solid var(--mut)}
.ch .p>svg{position:absolute;inset:0;width:100%%;height:100%%;overflow:visible}
.ch path{fill:none;stroke:var(--k);stroke-width:2;stroke-linejoin:round;stroke-linecap:round;vector-effect:non-scaling-stroke}
.ch path.est{stroke-dasharray:3 5}
.ch .g{position:absolute;left:0;right:0;bottom:var(--y);border-top:1px solid var(--line)}
.ch .g span{position:absolute;right:100%%;top:-.7em;padding-right:6px;font-size:.75rem;color:var(--mut)}
.ch .cs{position:absolute;inset:0;display:flex}
.ch .c{flex:1 1 0;min-width:0;outline:0}
.ch label.c{cursor:zoom-in}
.ch .c::before{content:"";position:absolute;top:0;bottom:0;left:var(--x);border-left:1px solid var(--mut);display:none}
.ch .c i{position:absolute;left:var(--x);bottom:var(--y);width:9px;height:9px;margin:0 0 -5px -5px;border-radius:50%%;background:var(--k);box-shadow:0 0 0 2px var(--bg);display:none}
.ch .v.z .c i{display:block}
.ch .c:hover::before,.ch .c:hover i,.ch .c:focus::before,.ch .c:focus i{display:block}
.ch .tp{position:absolute;z-index:3;top:4px;width:236px;left:clamp(0px,calc(var(--x) + 12px),calc(100%% - 236px));display:none;pointer-events:none;
padding:8px 10px;background:var(--card);border:1px solid var(--line);border-radius:6px;font-size:.8rem;line-height:1.5;color:var(--fg);text-align:left}
.ch .tp.r{left:max(0px,calc(var(--x) - 248px))}
.ch .c:hover .tp,.ch .c:focus .tp{display:block}
.ch .cs:hover .c:focus:not(:hover) .tp{display:none}
.ch .tp b,.ch .tp>span{display:block}
.ch .tp em{float:right;font-style:normal;font-variant-numeric:tabular-nums}
.ch .x{position:relative;height:2.6em;margin:4px 8px 0 40px;font-size:.75rem;color:var(--mut)}
.ch .x span{position:absolute;left:var(--x);transform:translateX(-50%%);text-align:center;white-space:nowrap}
""" % (";".join("--c%d:%s" % (i, s[2]) for i, s in enumerate(SERIES)), _dark, _dark)
CSS += "".join(".ch .s%d{--k:var(--c%d)}.ch #c%d:not(:checked)~.v .s%d{display:none}.ch #c%d:not(:checked)~.lg .s%d{opacity:.45;text-decoration:line-through}"
               ".ch #c%d:focus-visible~.lg .s%d{outline:2px solid var(--acc)}\n" % ((i,) * 8) for i in range(len(SERIES)))
# The browser scrolls to a control that gets the focus; a fixed one is always in view, so a click on the chart does not move the page.
NO_JUMP = ".ch>input{position:fixed;top:50%}\n"
FOOTNOTE = ('<p class="mut">* How the lines are smoothed: a month or week in which a measure was zero is not drawn as a drop to zero. Its line runs straight from the last active '
            'point to the next one, on the logarithmic scale of the chart. Zeros before the first and after the last active point are left out, so a line can start late or end early. '
            'Nothing else is smoothed: every point that is not zero sits at its exact value, there is no averaging, and the box shown on hover gives the real figure, including the zeros.</p>')


def height(v, top):
    """Position in percent. log10(1 + value), so that zero has a place: 0, 1, 10 and 100 sit at 0, 0.3, 1.04 and 2."""
    return 100.0 * math.log10(1 + v) / math.log10(1 + top)


def months(rows):
    """One point per month: the two rows of the changeover month are added up (total lines: the later one)."""
    res = []
    for r in rows:
        if not res or res[-1]["month"] != r["month"]:
            res.append(dict(r))
            continue
        a = res[-1]
        for key in [s[0] for s in SERIES] + ["hands_on_low_h", "hands_on_high_h"]:
            if key == "total_lines_of_code":
                a[key] = r[key]
            elif key == "claude_working_h":  # it starts in the middle of this month
                a[key] = r[key] if a[key] is None else None if r[key] is None else a[key] + r[key]
            else:
                a[key] = None if a[key] is None or r[key] is None else a[key] + r[key]
        a["to"] = r["to"]
    return res


def months_of_weeks(weekly):
    """One point per month, made of the whole weeks that end in it. Calendar months next to calendar weeks would let a reader subtract one
    from the other and get single days, so the public chart never shows both."""
    return months([dict(r, month=r["to"][:7]) for r in weekly])


def value(row, key):
    v = row[key]
    if v is None:
        return "no data"
    if key not in HOURS:
        return format(v, ",.0f")
    s = RN.sig2(v)
    return s if key != "hands_on_base_h" or not v else "%s (%s to %s)" % (s, RN.sig2(row["hands_on_low_h"]), RN.sig2(row["hands_on_high_h"]))


def bridge(rows):
    """Copies of the rows with `draw`: where to draw each measure when a line should not fall to zero. A zero between two active points
    sits on the straight line between them (on the chart's scale); zeros before the first or after the last active point are not drawn.
    The values themselves are not changed, so the hover box still says 0."""
    res = [dict(r, draw={}) for r in rows]
    for key in (s[0] for s in SERIES):
        last = None  # index of the last active point in this unbroken run of values
        for i, r in enumerate(rows):
            v = r[key]
            res[i]["draw"][key] = v or None
            if v is None:
                last = None
            elif v:
                if last is not None:
                    a, b = math.log10(1 + rows[last][key]), math.log10(1 + v)
                    for j in range(last + 1, i):
                        res[j]["draw"][key] = 10 ** (a + (b - a) * (j - last) / (i - last)) - 1
                last = i
    return res


def paths(rows, key, top, cls):
    """One path per unbroken run of values. Hands-on estimates made from commit times are dashed, up to the first measured point."""
    runs, cur, was = [], [], None
    for i, r in enumerate(rows):
        est = key == "hands_on_base_h" and r["basis"] == "git"
        v = r["draw"][key] if "draw" in r else r[key]
        if v is None:
            cur = []
            was = None
            continue
        pt = "%g %.1f" % (i + 0.5, 1000 - 10 * height(v, top))
        if was is None or est != was:
            joint = [pt] if was is None else [cur[-1], pt]
            cur = joint
            runs.append((est, cur))
        else:
            cur.append(pt)
        was = est
    return "".join('<path class="%s%s" d="M%s"/>' % (cls, " est" if est else "", "L".join(p) if len(p) > 1 else p[0] + "h0") for est, p in runs)


def plot(rows, heads, top, targets=None):
    n = len(rows)
    o = ['<div class="p">']
    t = 0
    while t <= top:
        name = "%dM" % (t // 1000000) if t >= 1000000 else "%dk" % (t // 1000) if t >= 1000 else str(t)
        o.append('<div class="g" style="--y:%.1f%%"><span>%s</span></div>' % (height(t, top), name))
        t = t * 10 or 1
    o.append('<svg viewBox="0 0 %d 1000" preserveAspectRatio="none" aria-hidden="true">%s</svg><div class="cs">'
             % (n, "".join(paths(rows, s[0], top, "s%d" % i) for i, s in enumerate(SERIES))))
    for i, r in enumerate(rows):
        dots = "".join('<i class="s%d" style="--y:%.1f%%"></i>' % (k, height(r[s[0]], top)) for k, s in enumerate(SERIES) if r[s[0]] is not None and (r[s[0]] or "draw" not in r))
        tip = "".join('<span class="s%d"><span class="k"></span>%s<em>%s</em></span>' % (k, s[1], value(r, s[0])) for k, s in enumerate(SERIES))
        tag, attr = ("label", ' for="z%d"' % targets[i]) if targets else ("span", ' tabindex="0"')
        o.append('<%s class="c"%s style="--x:%.2f%%">%s<span class="tp%s"><b>%s</b>%s</span></%s>'
                 % (tag, attr, 100 * (i + 0.5) / n, dots, " r" if i >= n / 2.0 else "", heads[i], tip, tag))
    o.append("</div></div>")
    return "".join(o)


def axis(marks, n):
    return '<div class="x">%s</div>' % "".join('<span style="--x:%.2f%%">%s</span>' % (100 * (i + 0.5) / n, t) for i, t in marks)


def window(first, n):
    """Start of the six weeks for a month whose first day is in week `first` (an index): the whole month always fits; the newest weeks end the last one."""
    return max(0, min(first, n - WINDOW))


def chart(timeline, weekly, first_week, public=False):
    weekly = [r for r in weekly or [] if r["week"] >= first_week]  # stored rows can be older than a changed week 1
    rows = months_of_weeks(weekly) if public else [r for r in months(timeline) if not weekly or r["to"] >= weekly[0]["from"]]
    if len(rows) < 2:
        return ""
    top = max([1] + [r[s[0]] for r in rows + weekly for s in SERIES if r[s[0]] is not None]) * 1.3
    mark = "*" if public else ""  # points to the footnote on smoothing
    if public:
        rows, weekly = bridge(rows), bridge(weekly)
    import render_timeline as RT
    names = ["%s (%s to %s)" % (RH.month_name(r["month"]), RH.day_name(r["from"]), RH.day_name(r["to"])) if public else RT.label(r) for r in rows]
    index = {r["from"]: i for i, r in enumerate(weekly)}
    o = ['<div class="ch" role="group" aria-label="Chart of activity over time">']
    o += ['<input type="checkbox" id="c%d" checked aria-label="Show %s">' % (i, s[1]) for i, s in enumerate(SERIES)]
    o.append('<div class="lg">%s</div>' % "".join('<label for="c%d" class="s%d"><span class="k"></span>%s</label>' % (i, i, s[1]) for i, s in enumerate(SERIES)))
    years = [i for i, r in enumerate(rows) if r["month"][5:] == "01"]
    marks = [(i, rows[i]["month"][:4]) for i in years] or [(0, rows[0]["month"][:4])]
    targets = list(range(1, len(rows) + 1)) if weekly else None
    o.append('<input type="radio" name="zoom" id="z0" checked aria-label="Whole period"><div class="v"><div class="hd"><b>Per month, %s to %s%s</b>%s</div>%s%s</div>'
             % (RH.month_name(rows[0]["month"]), RH.day_name(rows[-1]["to"]), mark, '<span class="mut">Click a month to see its weeks</span>' if weekly else "",
                plot(rows, names, top, targets), axis(marks, len(rows))))
    for k, r in enumerate(rows if weekly else [], 1):
        first = dt.date.fromisoformat(r["from"])
        a = window(index.get((first - dt.timedelta(days=first.weekday())).isoformat(), 0), len(weekly))  # 0: the month begins before week 1
        ws = weekly[a:a + WINDOW]
        nums = [W.week_number(w["week"], first_week) for w in ws]
        nav = "".join('<label for="z%d">%s</label>' % (t, text) for t, text in ((k - 1, "Earlier"), (0, "Whole period"), (k + 1, "Later"))
                      if text == "Whole period" or 1 <= t <= len(rows))
        o.append('<input type="radio" name="zoom" id="z%d" aria-label="%s, by week"><div class="v z"><div class="hd"><b>Per week, weeks %d to %d (%s to %s)%s</b>%s</div>%s%s</div>'
                 % (k, names[k - 1], nums[0], nums[-1], RH.day_name(ws[0]["from"]), RH.day_name(ws[-1]["to"]), mark, nav,
                    plot(ws, ["Week %d, %s" % (n, RN.week_days(w["week"])) for n, w in zip(nums, ws)], top),
                    axis([(i, "Wk %d<br>%s %d" % (n, RH.MONTHS[int(w["from"][5:7]) - 1][:3], int(w["from"][8:]))) for i, (n, w) in enumerate(zip(nums, ws))], len(ws))))
    o.append("</div>")
    o.append('<p class="mut">The scale is logarithmic: each grid line is ten times the one below it, so small and large measures fit together. '
             "Select a name to hide or show its line. The dashed part of hands-on hours is a rough estimate from commit times. "
             "Claude working hours start with the first transcripts. %s</p>"
             % ("A month here is the whole weeks that end in it, so it can differ a little from the calendar month." if public
                else "Lines touched is the column called lines written in the table. The first and last months can be partial."))
    if public:
        o.append(FOOTNOTE)
    return "".join(o)
