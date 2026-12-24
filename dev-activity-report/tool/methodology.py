"""Generates docs/methodology.html: one self-contained, publishable page that lets an outside reader repeat the whole method.
Generated from config.json plus the text below. No script, no external font, style sheet or image; the diagram is inline SVG; light and dark.
It names no organization, repository, login, person, e-mail address, host or home path, and holds no real usage number
(tests/test_history.py enforces this with a denylist built from config.json)."""
import html
import os

import rates as RT
import weeks as W

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "docs", "methodology.html")


def e(x):
    return html.escape(str(x), quote=True)


def p(t):
    return "<p>%s</p>" % t


def ul(items):
    return "<ul>%s</ul>" % "".join("<li>%s</li>" % i for i in items)


def code(t):
    return "<pre><code>%s</code></pre>" % e(t)


def c(t):
    return "<code>%s</code>" % e(t)


def table(head, rows, cls=""):
    o = ['<div class="scroll"><table%s><tr>' % (' class="%s"' % cls if cls else "")]
    o.append("".join("<th>%s</th>" % e(h) for h in head) + "</tr>")
    for r in rows:
        o.append("<tr>" + "".join("<td>%s</td>" % e(x) for x in r) + "</tr>")
    o.append("</table></div>")
    return "".join(o)


CSS = """
:root{--bg:#fff;--fg:#1b1f24;--mut:#5b6573;--card:#f3f5f8;--line:#d5dae1;--acc:#2457c5;--acc2:#8aa9e6}
@media (prefers-color-scheme:dark){:root{--bg:#14171c;--fg:#e6e9ee;--mut:#9aa4b2;--card:#1d222a;--line:#323a46;--acc:#7ea4f2;--acc2:#3a527f}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif}
main{max-width:860px;margin:0 auto;padding:16px 16px 64px}
h1{font-size:1.6rem;margin:.3em 0}h2{font-size:1.2rem;margin:2em 0 .4em;border-bottom:1px solid var(--line);padding-bottom:.2em}
h3{font-size:1.05rem;margin:1.4em 0 .3em}
p,li{overflow-wrap:anywhere}.mut{color:var(--mut);font-size:.92rem}
code{background:var(--card);padding:1px 4px;border-radius:3px;font-size:.92em}
pre{background:var(--card);padding:10px 12px;border-radius:6px;overflow-x:auto}pre code{background:none;padding:0}
.scroll{overflow-x:auto;max-width:100%}
table{border-collapse:collapse;width:100%;font-size:.92rem;margin:.6em 0}
th,td{padding:5px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{color:var(--mut);font-weight:600}
.est{font-style:italic;border-left:2px dashed var(--acc2)}
svg{max-width:100%;height:auto}
svg .box{fill:var(--card);stroke:var(--line)}svg text{fill:var(--fg);font:13px -apple-system,Helvetica,Arial,sans-serif}
svg .arrow{stroke:var(--acc);fill:none;stroke-width:2}svg .head{fill:var(--acc)}
"""


def diagram():
    boxes = [("Sources", "transcripts, git clones,", "billing and count answers"), ("Store", "raw answers kept as received", "never overwritten by less"),
             ("Analysis", "measured values, then", "estimates (low, base, high)"), ("Page", "one static HTML page", "and one data file")]
    o = ['<svg viewBox="0 0 800 110" role="img" aria-label="Sources feed a store, the store feeds the analysis, the analysis feeds the page"><title>Data flow</title>']
    for i, (a, b, d) in enumerate(boxes):
        x = 10 + i * 200
        o.append('<rect class="box" x="%d" y="15" width="170" height="80" rx="8"/>' % x)
        o.append('<text x="%d" y="40" font-weight="700">%s</text>' % (x + 10, e(a)))
        o.append('<text x="%d" y="62">%s</text><text x="%d" y="80">%s</text>' % (x + 10, e(b), x + 10, e(d)))
        if i < 3:
            o.append('<line class="arrow" x1="%d" y1="55" x2="%d" y2="55"/><polygon class="head" points="%d,55 %d,49 %d,61"/>' % (x + 172, x + 196, x + 198, x + 190, x + 190))
    o.append("</svg>")
    return "".join(o)


def long_prompts(cfg):
    """The higher price of some models for long prompts, as sentences."""
    return "".join(" %s costs %s times as much, for every kind of token, in a response whose prompt (input, cache reads and cache writes together) is over %s tokens."
                   % (m, v["long_prompt_multiplier"], format(v["long_prompt_tokens"], ","))
                   for m, v in cfg["prices"].items() if v.get("long_prompt_tokens") and v.get("long_prompt_multiplier"))


def render(cfg):
    ho, cy, hc, gh = cfg["hands_on"], cfg["cycle"], cfg["history"], cfg["github"]
    bc = hc["billing"]
    ss = hc["sessions"]
    labor = cfg["labor"]
    fc = cfg["file_classes"]
    o = []
    o.append('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
             '<meta name="color-scheme" content="light dark"><title>How the Development Activity Report is measured</title><style>%s</style></head><body><main>' % CSS)
    o.append("<h1>How the Development Activity Report is measured</h1>")
    o.append('<p class="mut">A method page for the weekly Development Activity Report and its history section. It is generated from the tool\'s configuration file, so every '
             "assumption value below is the value the tool uses. It holds no real usage numbers. A public copy of a report can leave parts out, such as the cost from people, the history tables and the breakdowns by day, project or repository; they are described here all the same.</p>")

    o.append("<h2>What this report is for</h2>")
    o.append(p("It answers four plain questions about one person's work with Claude Code. How much of their time did it take? How long did Claude work? "
               "What would the same output cost from people at public contract rates? What did it cost at list prices? "
               "A history section answers the same questions, as far as the data allows, for the years before Claude Code."))
    o.append(p("It is a measurement tool with stated assumptions. It is not a time sheet, a bill or an audit."))
    o.append(diagram())

    first = cfg["week_numbering"]["first_week"]
    o.append("<h2>Week numbers</h2>")
    o.append(ul([
        "A week is a whole calendar week (ISO 8601) in the configured time zone.",
        "Week 1 is the calendar week that holds the earliest counted commit, by author time, under the same whose-commits rule as the commit counts, with placeholder dates left out. Here it starts on %s (calendar week %s)." % (W.week_monday(first).isoformat(), first),
        "Week number = (Monday of the week &#8722; Monday of week 1) &#247; 7 + 1. Every calendar week counts, with or without activity, so numbers have no gaps and never restart at a new year.",
        "Week 1 is a fixed value in the configuration, not worked out again on each run, so an issued report keeps its number. Each run compares it with the earliest commit found and shows a warning on the page when they differ.",
        "Data files and page files keep the calendar label (year and week) as their key, with the week number beside it.",
        "The trend table covers only the weeks that have transcripts. Its all-time column starts at the first of those, not at week 1, and the page says which week that is.",
    ]))

    o.append("<h2>Measured values and estimates are kept apart</h2>")
    o.append(ul([
        "<strong>Measured</strong> means counted from a record: commits, lines, issues, pull requests, billing answers, transcript tokens, dates.",
        "<strong>Estimate</strong> means a value that depends on an assumed work rate or an assumed pause length. Estimates are always labeled estimate and always shown as low, base and high.",
        "<strong>Not available</strong> means the data does not exist or could not be fetched. It is stored as null and shown as &quot;not available&quot;. It is never shown as zero.",
        "A month before billing data exists is not available. A month in which the billing API answers with nothing, after data exists, is shown as &quot;0 reported&quot;.",
    ]))

    o.append("<h2>Where the data comes from, and the exact commands</h2>")
    o.append(p("Everything is read only toward GitHub. The tool uses Python 3.9 or later, the standard library only, plus the %s and %s command-line programs." % (c("gh"), c("git"))))
    o.append(table(["Source", "What is taken", "How it is retrieved"], [
        ["Claude Code transcripts", "counts, lengths, timestamps, model names, hashed ids; no prompt or reply text is stored",
         "files under the folder where Claude Code keeps session transcripts (a projects folder under .claude in the home folder); the tool reads them in place"],
        ["Merged pull requests", "per-file additions and deletions, creation and merge times",
         "gh api graphql, search query: is:pr author:<login> is:merged merged:<start>..<end>, one query per local day (the search returns at most 1,000 results)"],
        ["Git history", "per commit: author time, committer time, parent count, per-file line counts; no e-mail addresses or messages are kept; author names are read to apply the rules and only names that match a bot pattern are kept, in the data file, never on a page",
         "a bare single-branch clone of each repository (git clone --bare), refreshed with git fetch; then git log --first-parent -m (landing view and total lines), and for the commit view git log --no-merges --full-history --root -M --patch-with-raw -U0 (every non-merge commit; --full-history matters: without it, default history simplification drops side-branch commits that a merge hides)"],
        ["Issues", "number, created time, closed time, two yes or no flags (author is the owner, closer is the owner)",
         "gh api graphql, repository issues connection, first all issues, then those updated since the newest stored update"],
        ["Copilot premium requests", "requests, list value (gross amount), billed amount (net amount), by model, by month and by day",
         "gh api users/<login>/settings/billing/premium_request/usage?year=<year>&month=<month>[&day=<day>]"],
        ["Copilot usage, yearly", "all Copilot lines by date; used to fill a month the monthly report returns empty",
         "gh api users/<login>/settings/billing/usage?year=<year>"],
        ["Commit contributions", "GitHub's own monthly count, split into the repositories in scope and everything else (a count only)",
         "gh api graphql, user contributionsCollection(from, to) with commitContributionsByRepository"],
        ["GSA labor rates", "25th, 50th and 75th percentile ceiling rates per labor category", "see the GSA section below"],
        ["VS Code Copilot chat history", "per request: hashed id, time, model, prompt length, elapsed time if recorded; no text",
         "import-copilot, see the section on old computers"],
    ]))
    o.append(p("The billing endpoints need a sign-in that can read the user's billing (the user scope). If the sign-in lacks it, the tool says so, keeps what it has stored and does not guess."))

    o.append("<h2>Stored answers are never overwritten by less</h2>")
    o.append(ul([
        "Each fetched answer is stored as received, wrapped with the time it was fetched, the endpoint and the parameters. Fields that are not needed (such as repository names in billing lines) are dropped first.",
        "A closed period that is already stored is not fetched again unless the run is told to refresh everything. A period counts as closed only if the stored answer was fetched after the period ended (3 days allowed), so an answer first stored part-way through a month is fetched again. The current month and the previous month are always fetched again.",
        "A new yearly usage answer replaces the stored one only if no month holds less Copilot premium-request data than before (other products in the same answer, such as Actions minutes, are not counted).",
        "If a repository's clone cannot be read, its last stored per-commit rows are used and marked stale on the page; with no stored rows the commit-based figures are shown as not available, never as zero.",
        "The history data file carries a version. A file written by another version, or any error in the history code, leaves the weekly page and exports intact: the page then shows one line saying the history could not be shown, and a warning is printed.",
        "An answer that is empty, smaller than the stored one, or an error never replaces a stored non-empty answer. Both are kept: the new answer is saved next to the old one with the suffix .rejected.json, and the history data file lists it as a flag.",
        "At most %d calls run at the same time." % min(8, int(bc["parallel"])),
        "The billing API keeps only %d months. Older answers cannot be fetched at all, so the stored copies are the long-term record. A fetch attempt for an age the API refuses is recorded and not repeated." % bc["window_months"],
        "If the first billing call fails because of sign-in, scope, network or rate limit, the rest of the billing calls are skipped for that run instead of repeating the failure.",
        "The private copy of imported chat files (which contain prompts) is kept in a separate private folder with owner-only permissions. It is never published, exported or uploaded, and the privacy scan skips it by design.",
    ]))

    o.append("<h2>Formulas and assumptions: the weekly measures</h2>")
    o.append("<h3>Hands-on time (estimate)</h3>")
    o.append(p("A human event is a typed prompt, a slash command, a typed shell command, an answer to a question box, an interrupt or a permission refusal. "
               "Each event at time t covers the interval from t minus (compose time + read time + overhead) to t."))
    o.append(table(["Assumption", "Value"], [
        ["Typing speed", "%s characters a minute" % ho["typing_chars_per_min"]],
        ["Reading speed", "%s words a minute" % ho["reading_words_per_min"]],
        ["Compose time cap", "%s minutes, and never longer than the time since the previous event" % ho["compose_cap_min"]],
        ["Read time cap", "%s minutes" % ho["read_cap_min"]],
        ["Overhead per event", "%s seconds" % ho["overhead_s"]],
        ["Block gap for the high figure", "idle gaps up to %s minutes are filled" % ho["block_gap_min"]],
    ]))
    o.append(p("Intervals from all sessions are merged into one union, so one person is never counted twice. Low uses compose time and overhead only, base adds reading time, high also fills idle gaps up to the block gap. "
               "Each interval is clipped to the week. The invariant low &#8804; base &#8804; high &#8804; hours in the week is checked and stored."))
    o.append("<h3>Claude working time</h3>")
    o.append(p("Per transcript file, in time order, the gap between two records counts as running unless Claude had finished its turn, was waiting for the person, "
               "was waiting for a helper agent it started, or the gap runs from a typed record to another typed record. Each credited gap is capped at %d seconds. "
               "A wait for a helper agent is capped at %d seconds and is not part of any total. Time with a sleep, monitor or wake-up call open is reported as waiting or polling." % (cy["gap_cap_s"], cy["subagent_wait_cap_s"])))
    o.append("<h3>Equivalent human effort and cost (estimate)</h3>")
    o.append(p("Hours = driver &#215; unit rate. Low uses the faster rate and the 25th percentile price, base the middle rate and the 50th percentile price, high the slower rate and the 75th percentile price. "
               "Cost = hours &#215; the GSA rate. The result is a replacement cost at contract ceiling rates. It is not a salary and not money saved."))
    rows = []
    for key, s in labor.items():
        if "rate" in s:
            r = s["rate"]
            rows.append([s["title"], s["driver"], "%s per hour" % s["unit"].split()[0], "%s / %s / %s" % (r["low_hours"], r["base"], r["high_hours"])])
        elif "hours_per_unit" in s:
            r = s["hours_per_unit"]
            rows.append([s["title"], s["driver"], "hours each", "%s / %s / %s" % (r["low"], r["base"], r["high"])])
        else:
            r = s["minutes_per_unit"]
            rows.append([s["title"], s["driver"], "minutes each", "%s / %s / %s" % (r["low"], r["base"], r["high"])])
    o.append(table(["Category", "Driver", "Unit", "Rate: low / base / high"], rows))
    o.append(p("Lines per hour and words per hour are assumptions. In the rate rows, the low column is the faster rate (fewer hours) and the high column is the slower rate (more hours). "
               "Documentation lines are turned into words at %s words per line, the measured average for Markdown files." % cfg["words_per_doc_line"]))
    o.append("<h3>File classes</h3>")
    o.append(p("Each changed file is placed in one class by its path, in this order: excluded, documents, test, config, code, other. "
               "A file's added lines are capped at %s per file in the pull-request and history estimates. Deletions are never credited." % gh["per_file_line_cap"]))
    o.append(ul([
        "Excluded file names: %s." % ", ".join(fc["excluded_basenames"]),
        "Excluded suffixes: %s." % ", ".join(fc["excluded_suffixes"]),
        "Excluded folder names (a file below any of them): %s; also any folder whose name ends in %s." % (", ".join(fc["excluded_dirs"]), ", ".join(fc["excluded_dir_suffixes"])),
        "Excluded generated-file markers (a path containing): %s." % ", ".join(fc["excluded_substrings"]),
        "Documents: suffixes %s." % ", ".join(fc["docs_suffixes"]),
        "Test: a file in a test folder (%s) or with a test name pattern (%s), among code and config suffixes." % (", ".join(fc["test_dirs"]), ", ".join(fc["test_name_patterns"])),
        "Config: suffixes %s, plus the files named %s and the folder %s." % (", ".join(fc["config_suffixes"]), ", ".join(fc["config_basenames"]), ", ".join(fc.get("config_dirs", []))),
        "Code: suffixes %s." % ", ".join(fc["code_suffixes"]),
    ]))
    o.append("<h3>List-price cost</h3>")
    o.append(p("Tokens from each model response (counted once even when copied into several files) times public list prices, in US dollars per million tokens. "
               "A 5-minute cache write costs %s times the input price, a 1-hour cache write %s times, and a cache read %s times unless a model lists its own cache read price. "
               "This is a yardstick for a subscription, not a bill.%s" % (cfg["cache_write_5m_mult"], cfg["cache_write_1h_mult"], cfg["cache_read_mult"], long_prompts(cfg))))
    o.append(table(["Model", "Input", "Output", "Cache read (if set)"], [[m, v["input"], v["output"], v.get("cache_read", "")] for m, v in cfg["prices"].items()]))

    o.append("<h2>Code and issue measures</h2>")
    o.append(ul([
        "A line is a non-blank physical line. A code file is one the classes above call code, test or config.",
        "History is read from each repository's default branch. Each first-parent commit, merges included, is compared with its first parent, with rename detection and zero context. Commits are dated by committer time in the configured time zone.",
        "Per hunk, with a = non-blank lines added and r = non-blank lines removed: modified = min(a, r); lines touched = a; lines deleted = r minus modified.",
        "Total lines of code is the count of non-blank lines in all code files in the tree of the last first-parent commit before the end of the period. It is a stock, so it is never summed over time.",
        "Built-in check: for every repository and period, the change in total lines of code must equal lines touched minus lines removed, over all authors. The difference is stored as the residual and a non-zero value is a warning.",
        "In repositories shared with other people, lines count only when the commit author name matches the owner pattern in the configuration, and issues count only when the author or closer is the owner. In the owner's own repositories every author counts, because the other authors are agents and bots.",
    ]))

    o.append("<h2>The history section</h2>")
    o.append(p("The history covers the months from %s to the day before the first measured week (%s), by month and by year. The last month is partial, so nothing overlaps the weekly trend." % (hc["start_month"], "the Sunday before the first weekly report")))
    o.append("<h3>Measured, by month</h3>")
    o.append(ul([
        "Commits: non-merge commits reachable from each repository's default branch, dated by author time (when the work was done). In the owner's own repositories every commit counts, whoever wrote it, because the other authors are agents and bots; in shared repositories only commits whose author name matches the owner pattern count. Commits by AI app-builder accounts (a configurable list of account names, labeled for example Lovable) are reported separately as a measured count, so the reader can see how much of the work they wrote. Any other account whose name ends in [bot] is listed in the data file.",
        "Active days: days with a counted commit or a Copilot request. Commit days alone are shown too. When a month has no Copilot day data, the active days are commit days only, and the basis is stated.",
        "Lines touched and lines deleted: each distinct non-merge commit is compared with its own parent and dated by author time, so work counts when it was written, including rework inside a branch. The line definitions above apply. This differs from the weekly measure, which uses first-parent commits dated by when they landed on the default branch (one merge can land a whole branch on one day). The landed view is kept in the data file as lines touched landed and lines deleted landed. A commit that is in several repositories counts once.",
        "Total lines at month end: the first-parent stock described above. It is a level, not a flow, and uses landing dates.",
        "Issues created and closed, pull requests merged, GitHub's own commit contributions split into in scope and outside scope.",
        "Copilot premium requests (total and by model), list value (gross) and billed (net) in US dollars. These requests are weighted by model multipliers and leave out the models included in the plan. They are not a count of prompts and are never labeled as prompts.",
        "Source order for a month: the monthly premium-request report if it has requests; otherwise the yearly usage report if it has Copilot premium lines for that month (no model split); otherwise figures recorded by hand (below); otherwise, after the first month that has any data, the month shows 0 reported; before that, not available. The source used is recorded for every month, and a month taken from hand-recorded figures is named as recorded by hand, with the date they were observed.",
        "Recorded by hand: figures seen elsewhere (for example billing answers read from a terminal on an earlier date) can be loaded from a small JSON file with the option --billing-file. They are stored as their own answer with their provenance and have the lowest priority: any non-empty API answer for the month wins, and a zero from the API never replaces them. A recorded zero from the caveat month on follows the zero caveat.",
        "Sign-in scopes: GitHub's contribution counts silently leave out private work when the sign-in lacks the user scope. The tool reads the scopes from the response header of a plain user request. When the scope is missing, the contribution fields are not available (null), not the low numbers, and the answers fetched that way are marked as limited and are replaced by a later full answer even when that one is smaller. The billing endpoints need the same scope.",
        "From %s on, a zero from the API carries the caveat that the billing report may have changed, so zero means reported zero." % bc["zero_caveat_from"],
    ]))
    o.append("<h3>The chart</h3>")
    o.append(p("The report's chart shows the monthly figures on a logarithmic scale: a value is placed at log10(1 + value), so zero can be shown and each grid line is ten times the one below it. The six-week views use the same calculation with calendar weeks as periods, so the weeks add up to the months. Pull requests are placed in the week they merged. Hands-on hours from commit times are drawn dashed, because they are estimates."))
    o.append("<h3>Estimated, by month</h3>")
    o.append(p('<strong class="est">Hands-on hours (estimate).</strong> The distinct, sorted times of counted commits and imported chat requests are grouped into work sessions. '
               "An event joins a session when it is at most G minutes after the previous event. Each session starts L minutes before its first event and ends at its last event. "
               "Sessions are merged where they overlap, then clipped to the month, so low &#8804; base &#8804; high &#8804; hours in the month. Commits with a placeholder date are excluded. The low estimate leaves out commits by the AI app-builder accounts as events; base and high include them, because such a commit answers a prompt."))
    o.append(table(["Level", "G, gap in minutes", "L, lead-in in minutes"], [[lvl, ss["gap_min"][lvl], ss["lead_in_min"][lvl]] for lvl in ("low", "base", "high")]))
    o.append(p("These six values are unvalidated assumptions. They were not tuned to reach a result. " + e(ss["note"])))
    o.append(p('<strong class="est">Equivalent hours and cost (estimate).</strong> Added lines in counted commits (each against its own parent, dated by author time), by file class, with the per-file cap, are turned into hours with the same unit rates as above, '
               "for only these categories: %s. The other drivers (reviewer runs, research, system administration, project management) exist only with Claude Code. "
               "Hours are priced with the GSA rates. Commits that add more than %s lines in counted files are treated as imports and left out; they are counted and listed as excluded. The threshold is an assumption and is not tuned. "
               "This estimate is driven by commits, not by merged pull requests, so it is not comparable with the weekly figure." % (
                   ", ".join(labor[k]["title"] for k in hc["equivalent_categories"]), format(hc["bulk_commit_added_lines"], ","))))
    o.append("<h3>Not available</h3>")
    o.append(p("Claude working time does not exist before Claude Code. Copilot running time is not available: the chat files hold two elapsed-time fields (the file's own elapsed value and the timing record's total) that disagree, and which one is the running time (the total appears to include waiting for the person) is not established. The tool keeps both fields in the import and shows neither as running time."))
    o.append("<h3>Placeholder dates</h3>")
    o.append(p("%s Their count is reported as undated." % e(hc["placeholder_note"])))
    o.append("<h2>De-duplication</h2>")
    o.append(ul([
        "One model response is written as several transcript lines with the same message id. Usage is counted once per message id, keeping the line with the largest output count.",
        "Resumed or forked sessions copy records into other files. Tool calls are de-duplicated by tool call id, user records by their own id.",
        "A commit that is in several repositories (a copied history) is counted once: as a commit by its sha, and for lines (written view) from the first repository by name that holds it; the landed view takes the first repository where it is a first-parent commit. The history data file reports how many commits were in more than one repository and how many lines this removes.",
        "Total lines of code is a stock summed over repositories and is not de-duplicated, because a copy is a real file in a real repository. The data file reports, for the end of the period, how many lines are copies of the same content in another repository.",
        "Imported chat requests are de-duplicated across imports by a hash of the session id and request id. The first import keeps a request; later imports skip it.",
    ]))

    o.append("<h2>GSA rates: method and source</h2>")
    o.append(p("Rates are public contract ceiling rates from the General Services Administration CALC+ service, fully burdened. For each labor category the tool asks the public API once, "
               "with only the category title, and stores the 25th, 50th and 75th percentile of the ceiling rates and the number of rates behind them. The snapshot is a committed file, so a normal run never touches the network for rates. "
               "Refresh it once a quarter."))
    o.append(code("%s?search=labor_category:<title>&page_size=1" % RT.URL))
    o.append(p("Percentiles come from the aggregation named histogram_percentiles in the answer. These are ceiling rates, not salaries, and they are not what a person was paid."))
    snap = RT.load(HERE)
    if snap:
        o.append(p("The values in use (public data, snapshot fetched %s), in US dollars per hour:" % e(snap.get("fetched", ""))))
        o.append(table(["Labor category", "Rates behind it", "25th percentile", "50th percentile", "75th percentile"],
                       [[v["title"], v["count"], "%.2f" % v["p25"], "%.2f" % v["p50"], "%.2f" % v["p75"]] for k_, v in snap["rates"].items() if k_ in set(hc["equivalent_categories"]) | set(labor)]))

    o.append("<h2>Importing Copilot chat history from another computer</h2>")
    o.append(p("VS Code keeps Copilot chat history in its user data folder. Copy the whole User folder, or only its workspaceStorage and globalStorage folders, from the old computer."))
    o.append(table(["System", "Location of the User folder"], [
        ["macOS", "~/Library/Application Support/Code/User"],
        ["Windows", "%APPDATA%\\Code\\User"],
        ["Linux", "~/.config/Code/User"],
    ]))
    o.append(p("Chat files are in workspaceStorage/&lt;folder id&gt;/chatSessions (json or jsonl files) and globalStorage/emptyWindowChatSessions. "
               "Older versions kept sessions under the interactive.sessions key of each state.vscdb database. "
               "A jsonl file is a first snapshot line followed by patch lines (set, push, delete), which the importer applies in order."))
    o.append(code("python3 usage_report.py --out <output folder> import-copilot --path <copied User folder> --label <name for this computer>"))
    o.append(ul([
        "The source folder is opened read only and is never changed. A missing or unreadable folder stops the import with exit status 2.",
        "A state.vscdb database (and its state.vscdb.backup) is copied together with its -wal file into a private temporary folder with owner-only permissions, opened there so that pending write-ahead-log content is read, and the copy is deleted at once. The source is never changed. A corrupt database is counted as unreadable, not as read.",
        "A repeated import merges into the stored rows of its label by request id and never removes rows (VS Code deletes old sessions itself). Labels are compared without regard to case. An import that finds no chat session exits with status 2 and writes nothing. If some files or folders could not be read, what could be read is imported, the stored rows are kept, the counts of unreadable files and folders are printed, and the exit status is 3.",
        "A request with no time of its own takes the time of its session (creation time for the first request, last-message time for the others) and is flagged approximate. Requests that VS Code started itself (a flag in the file) are kept but are not human events: they are left out of sessions and active days.",
        "Per request, only a hashed id, the time, the model, the prompt length in characters and the elapsed milliseconds (when recorded) are kept in the output. No text, path or workspace name is kept there.",
        "The chat files that were used are copied to a private folder (owner-only permissions), which holds prompts and is never published.",
    ]))

    o.append("<h2>Worked example (synthetic numbers)</h2>")
    o.append(p("Invented commits, to show the arithmetic. Settings used: base gap 45 minutes, base lead-in 30 minutes; Software Engineer base rate 25 lines per hour."))
    o.append(ul([
        "<strong>Hands-on, base.</strong> Commits at 10:00, 10:20, 10:50 and 14:00 on one day. The first three are at most 45 minutes apart, so they form one session from 09:30 (30 minutes before 10:00) to 10:50 = 80 minutes. The 14:00 commit is 190 minutes later, so it starts a second session from 13:30 to 14:00 = 30 minutes. Total 110 minutes = 1.83 hours (estimate).",
        "<strong>Equivalent hours, base.</strong> One commit adds 400 code lines and 100 test lines (Test Engineer base rate 35 lines per hour) and 600 words of documents (Technical Writer base rate 400 words per hour): 400/25 + 100/35 + 600/400 = 16 + 2.86 + 1.5 = 20.4 hours. Each is then priced at the 50th percentile rate of its category.",
        "<strong>Lines touched.</strong> One file, one commit. Hunk 1 adds 3 non-blank lines and removes none: touched 3, deleted 0. Hunk 2 adds 2 and removes 5: modified = min(2, 5) = 2; touched = 2; deleted = 5 minus 2 = 3. The commit touched 5 lines and deleted 3. It counts in the month of its author date.",
    ]))
    o.append(p("This page, with the settings it prints, is meant to be enough to rebuild the calculations in any language. The scripts that do them are in the folder above this page."))
    o.append("<h2>Checks that guard the numbers</h2>")
    o.append(ul([
        "Unit tests with synthetic data cover every rule on this page, including that stored data is never overwritten by empty, smaller or failed answers, that missing is null and not zero, work-session grouping against a hand-computed example, month clipping across a daylight-saving change, and de-duplication.",
        "The trend table and its all-time column are byte-identical with and without the history section.",
        "Independent recount: recount the commits and lines for a chosen year with plain git commands in a separate script and compare with the tool's figures for that year; they must be equal.",
        "Privacy scan: no stored output file may contain an e-mail domain, a home path or a temporary path.",
        "This page is tested for leaks against a denylist built from the configuration, with a negative control that proves the test catches a planted leak. Another test fails when this page is out of date with the configuration.",
        "A price check compares configured prices with the cost Claude Code recorded for its own sessions.",
    ]))

    o.append("<h2>Limits</h2>")
    o.append(ul([
        "Typing and reading speeds, overhead, caps, lines per hour, session gaps and lead-ins, and the bulk threshold are assumptions. Do not tune them to get a nicer number.",
        "Transcripts exist only for the computers they were saved on. Cloud sessions and other computers are missing unless exported.",
        "Code lines count default branches only. A commit author name is the only way to tell whose work it is in shared repositories, so a differently spelled name is missed.",
        "Commit times are a thin record of work. Long reading, design and meetings leave no commit. The hands-on estimate from commits is a rough lower bound of different shape than the weekly measure and is not comparable with it.",
        "GitHub reports only what it keeps. Billing answers older than %d months are gone unless they were stored while available." % bc["window_months"],
        "Equivalent cost at contract ceiling rates is a replacement cost, not savings. Pull-request and commit line counts include moved and extracted code as new lines.",
    ]))

    o.append("<h2>How to run it</h2>")
    o.append(code("python3 usage_report.py --out <output folder> run                       # the last complete week, then the history refresh\n"
                  "python3 usage_report.py --out <output folder> backfill --from <week>      # every week from <week>\n"
                  "python3 usage_report.py --out <output folder> history                     # fetch, preserve, recompute the history data\n"
                  "python3 usage_report.py --out <output folder> history --billing-file <recorded figures file>   # load hand-recorded billing figures\n"
                  "python3 usage_report.py --out <output folder> history --refresh-all       # fetch closed periods again (stored non-empty data is still never replaced by less)\n"
                  "python3 usage_report.py --out <output folder> import-copilot --path <folder> --label <name>\n"
                  "python3 usage_report.py --out <output folder> render --week <week>        # re-render a page from stored data\n"
                  "python3 usage_report.py methodology                                       # regenerate this page\n"
                  "python3 -m unittest discover -s tests                                     # tests"))
    o.append(p("Exit status: 0 clean, 2 refused (nothing written), 3 written but incomplete (a data source failed; read the messages)."))

    o.append("<h2>Example output (synthetic)</h2>")
    o.append(p("The values below are invented to show the shape. They are not data."))
    o.append('<div class="scroll"><table><tr><th>Month</th><th>Commits</th><th>Active days</th><th>Copilot premium requests</th>'
             '<th class="est">Hands-on hours, est. base (low to high)</th></tr>'
             '<tr><td>Example A</td><td>100</td><td>10</td><td>not available</td><td class="est">20.0 (10.0 to 40.0)</td></tr>'
             '<tr><td>Example B</td><td>50</td><td>5</td><td>0 reported</td><td class="est">8.0 (4.0 to 16.0)</td></tr></table></div>')
    o.append(p('<span class="mut">Estimate columns are italic with a dashed edge. A value that is not available is never shown as zero.</span>'))
    o.append("</main></body></html>")
    return "".join(o) + "\n"


def write(cfg, path=None):
    path = path or PAGE
    os.makedirs(os.path.dirname(path), exist_ok=True)
    text = render(cfg)
    tmp = path + ".tmp-%d" % os.getpid()
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, path)
    return path
