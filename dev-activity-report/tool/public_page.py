"""The public copy of one weekly page: no names, no working times, no sections by day, project, repository or pull request.
`render_week(public=True)` leaves the sections out while the page is built. This module then puts neutral labels in place of names, speaks
about "the owner" instead of "you", and refuses to return a page that still holds anything on the forbidden list."""
import html
import json
import os
import re

import render as RN

LABELS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "labels.json")
REMOVED_HEADINGS = ("Hands-on time by day", "Claude working time by project", "By project (best estimate)", "The five pull requests with the most credited hours",
                    "Code and issues by repository", "By month, last", "By year", "Month by month,", "Before Claude Code", "What the same output would cost",
                    "Equivalent cost", "GSA", "Days with activity")
# Exact sentences of the private page, and what the public page says instead.
WORDING = (
    ("some drivers or rates were not available (GitHub or GSA).", "some inputs were not available."),
    ("all repositories; shared ones count yours only", "all repositories; shared ones count the owner's only"),
    ("shared repositories count yours only", "shared repositories count the owner's only"),
    ("Claude Code transcripts on this computer", "Claude Code transcripts of the owner's computers"),
    ("overhead time before each thing you did", "overhead time before each thing the owner did"),
    ("GitHub search for your login", "GitHub search for the owner's login"),
    (" are in the month-by-month table.", " are in the chart below."),
    ("week 1 on, by month", "week 1 on"),
    ("since your previous action", "since the previous action"),
    ("was waiting for you to answer", "was waiting for the owner to answer"),
    ("You pay a subscription, so this", "The owner pays a subscription, so this"),
    ("GitHub for your login only", "GitHub for the owner's login only"),
    ("shown separately in the tile and in the repository table.", "shown separately in the tile."),
    (" Change code_repos.exclude and file_classes in config.json to change what is counted; the figures above would then change.", ""),
    ("Transcripts only cover this computer. Sessions that were never saved are missing. Folder names are mapped to a short project list; anything else shows as other.",
     "Transcripts cover only the computers the owner still has files from. Sessions that were never saved are missing."),
    ("hours with fixed rates, then priced with GSA median, 25th and 75th percentile ceiling rates. Lines per hour are assumptions, not measurements. The low column uses the faster rate and the lower price; the high column the slower rate and the higher price.",
     "hours with fixed rates. Lines per hour are assumptions, not measurements: the low figure uses the faster rate, the high figure the slower one. Moved code and blank lines count as new work. At most 1,500 lines per file are counted."),
)
# Sentences with a date: the date of a day next to weekly figures says too much.
UNDATED = (
    (re.compile(r"the earliest commit found is from \d{4}-\d\d-\d\d"), "the earliest commit found is from another week"),
    (re.compile(r"((?:The p|P|the p)ull-request data is from) \d{4}-\d\d-\d\d[^.<]*"), r"\1 an earlier run"),
    (re.compile(r"\(stored copy from [^)]*\)"), "(stored copy)"),
    (re.compile(r"\bday \d{4}-\d\d-\d\d has"), "one day has"),
)
_MON = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
ADDED_NOTE = ('<p class="mut">This is a public copy of a private weekly report. The breakdowns by day, project, repository and pull request, and the estimate of what the work would cost from people, are left out. '
              'The totals are not changed.</p>')
LABEL_NOTE = " Where a project or repository is mentioned it has a neutral label, which stays the same in every published report.</p>"
FORBIDDEN = (
    ("clock time", re.compile(r"\b\d{1,2}:\d{2}\b")),
    ("single day", re.compile(r"\b20\d\d-\d\d-\d\d\b")),  # a dated figure next to the weekly ones gives part of a week away
    ("single day", re.compile(r"\b(?:on|since|as of)\s+(?:%s\s+\d{1,2}|\d{1,2}\s+%s)\b" % (_MON, _MON))),
    ("clock time", re.compile(r"\b\d{1,2}(?:[.:]\d\d)?\s?(?:[ap]m|[ap]\.m\.)(?!\w)", re.I)),
    ("weekday name", re.compile(r"\b(?:(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day|Mon|Tue|Wed|Thu|Fri|Sat|Sun)s?\b")),
    ("time zone", re.compile(r"\b(?:E[SD]T|C[SD]T|M[SD]T|P[SD]T|UTC|GMT)\b|\b(?:America|Europe|Asia|Africa|Australia|Pacific|Atlantic)/\w+")),
    ("home path", re.compile(r"/Users" r"/|/home/|~/")),
    ("e-mail address", re.compile(r"[\w.+-]+@[\w-]+\.\w{2,}")),
    ("words to the owner", re.compile(r"\byou(?:r|rs)?\b", re.I)),
    ("script or outside request", re.compile(r"<script|<link|<img|<iframe|https?://(?!www\.w3\.org/)|url\(", re.I)),
)


class Refused(Exception):
    """The page is not safe to publish; the message says why. Nothing is written."""


def load_labels(path=LABELS):
    if not os.path.exists(path):
        raise Refused("labels.json is missing: it gives each project and repository its neutral label. Start it with "
                      '{"projects": {}, "repositories": {}, "phrases": {}} next to the scripts; the next run names what has to go in')
    with open(path) as f:
        lab = json.load(f)
    for kind in ("projects", "repositories"):
        v = list(lab[kind].values())
        if len(set(v)) != len(v):
            raise Refused("labels.json: a label in %s is used twice" % kind)
    return lab


def names(w, cfg):
    """Every project and repository name the week or the settings know: (projects, repositories)."""
    pr = {r["name"] for r in cfg.get("project_rules", [])} | set(w["cycle"]["by_project"]) | set(w["hands_on"].get("by_project") or {})
    cr = cfg.get("code_repos") or {}
    rp = {r["repo"] for r in ((w.get("code") or {}).get("repos") or [])} | set(cr.get("extra", [])) | set(cr.get("shared_repos", []))
    rp |= {p["repo"] for p in ((w.get("github") or {}).get("top_prs") or [])}
    return pr - {"other", "unknown"}, rp


def _word(name):
    return re.compile(r"(?<![\w-])%s(?![\w-])" % re.escape(html.escape(name, quote=True)), re.I)


def swaps(w, cfg, lab):
    """(real name, label) pairs, longest name first. A repository label wins when a project has the same name."""
    pr, rp = names(w, cfg)
    missing = sorted(pr - set(lab["projects"])) + sorted(rp - set(lab["repositories"]))
    if missing:
        raise Refused("no neutral label for: %s. Add each one at the end of labels.json with the next free label; never change an existing label." % ", ".join(missing))
    repo = {}
    for full, label in lab["repositories"].items():
        repo[full] = repo[full.split("/")[-1]] = label
    low = {k.lower() for k in repo}
    m = {k: v for k, v in lab["projects"].items() if k.lower() not in low}
    m.update(repo)
    return sorted(m.items(), key=lambda kv: (-len(kv[0]), kv[0]))


def private_words(cfg):
    cr = cfg.get("code_repos") or {}
    ws = {cr.get("owner", "")} | {r.split("/")[0] for r in cr.get("extra", [])} | set((cr.get("owner_author_regex") or "").split("|"))
    ws |= {r["contains"] for r in cfg.get("project_rules", [])}
    return sorted(x for x in ws if len(x) > 2)


def check(page, w, cfg, lab):
    """Every reason the page must not be published; an empty list means none was found."""
    bad = ["heading left in: " + h for h in REMOVED_HEADINGS if h in page]
    for name, _ in swaps(w, cfg, lab):
        if _word(name).search(page):
            bad.append("private name left in: " + name)
    for x in private_words(cfg):
        if x.lower() in page.lower():
            bad.append("private word left in: " + x)
    for x in lab.get("phrases") or {}:
        if x in page:
            bad.append("private phrase left in: " + x)
    text = html.unescape(re.sub(r"<style>.*?</style>", "", page, flags=re.S))
    for what, rx in FORBIDDEN:
        m = rx.search(text)
        if m:
            bad.append("%s left in: ...%s..." % (what, text[max(0, m.start() - 40):m.end() + 40]))
    for p in ((w.get("github") or {}).get("top_prs") or []):
        if p.get("title") and html.escape(p["title"], quote=True) in page:
            bad.append("pull request title left in: #%s" % p.get("number"))
    return bad


def build(w, tr, hist, cfg, first_week, lab=None):
    lab = lab or load_labels()
    pairs = swaps(w, cfg, lab)
    known = set(cfg["prices"]) | {"unknown"}
    odd = sorted({m for b in (w["cycle"], w["efficiency"]) for m in b["by_model"]} | set(w["usage"].get("unknown_models") or []), key=len, reverse=True)
    page = RN.render_week(w, tr, hist, first_week=first_week, public=True)
    for rx, b in UNDATED:
        page = rx.sub(b, page)
    if '<div class="ch"' not in page:  # no history, no chart to point to
        page = re.sub(r" Weeks 1 to \d+ are in the month-by-month table\.", "", page)
    for a, b in WORDING:
        page = page.replace(html.escape(a, quote=True), html.escape(b, quote=True)).replace(a, b)
    for a, b in (lab.get("phrases") or {}).items():
        page = page.replace(a, b)
    for m in odd:  # a model name can hold an account number or a customer's name
        if m not in known:
            page = page.replace(html.escape(m, quote=True), "other model")
    for name, label in pairs:
        page = _word(name).sub(label, page)
    page = re.sub(r"\bthe (Repository \d+) repository\b", r"\1", page)
    page = re.sub(r"\b(Repository \d+) (\d{1,3}(?:,\d{3})+)", r"\1: \2", page)
    added = ADDED_NOTE.replace("</p>", LABEL_NOTE) if re.search(r"\b(?:Repository \d+|Project [A-Z])\b", page) else ADDED_NOTE
    page = page.replace("<h2>This week at a glance</h2>", added + "<h2>This week at a glance</h2>", 1)
    bad = check(page, w, cfg, lab)
    if bad:
        raise Refused("; ".join(bad))
    return page
