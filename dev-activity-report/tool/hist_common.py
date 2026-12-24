"""Shared helpers for the "Before Claude Code" history: months, preservation of fetched answers, the gh REST call, work sessions.
Python 3.9, standard library only. No network except through `gh`; read-only toward GitHub."""
import datetime as dt
import json
import os
import re
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor

import weeks as W

NOT_AVAILABLE = None  # a missing value is null in every file, never zero


# ---------------------------------------------------------------- months
def month_key(y, m):
    return "%04d-%02d" % (y, m)


def parse_month(s):
    m = re.match(r"^(\d{4})-(\d{2})$", s)
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise ValueError("bad month %r, expected YYYY-MM" % s)
    return int(m.group(1)), int(m.group(2))


def next_month(s):
    y, m = parse_month(s)
    return month_key(y + (m == 12), 1 if m == 12 else m + 1)


def prev_month(s):
    y, m = parse_month(s)
    return month_key(y - (m == 1), 12 if m == 1 else m - 1)


def month_range(a, b):
    out = []
    cur = a
    while cur <= b:
        out.append(cur)
        cur = next_month(cur)
    return out


def months_between(a, b):
    """Whole months from a to b (b - a)."""
    ya, ma = parse_month(a)
    yb, mb = parse_month(b)
    return (yb - ya) * 12 + (mb - ma)


def history_end(cfg):
    """Last day of the history: the day before the Monday of the first measured week (config first_week_default, never before week 1)."""
    first = max(cfg["first_week_default"], (cfg.get("week_numbering") or {}).get("first_week") or "")
    return W.week_monday(first) - dt.timedelta(days=1)


def month_bounds(month, tz, end_date=None):
    """(start_epoch, end_epoch_exclusive) of a calendar month in tz, clipped so it ends after `end_date` (a date) when given.
    Returns None when the clipped month is empty."""
    y, m = parse_month(month)
    a = dt.datetime(y, m, 1, tzinfo=tz)
    ny, nm = parse_month(next_month(month))
    b = dt.datetime(ny, nm, 1, tzinfo=tz)
    if end_date is not None:
        e = end_date + dt.timedelta(days=1)
        e = dt.datetime(e.year, e.month, e.day, tzinfo=tz)
        b = min(b, e)
    if a >= b:
        return None
    return a.timestamp(), b.timestamp()


def month_of_epoch(ts, tz):
    d = dt.datetime.fromtimestamp(ts, tz)
    return month_key(d.year, d.month)


def day_of_epoch(ts, tz):
    return dt.datetime.fromtimestamp(ts, tz).date().isoformat()


def days_in_month(month):
    y, m = parse_month(month)
    ny, nm = parse_month(next_month(month))
    return (dt.date(ny, nm, 1) - dt.date(y, m, 1)).days


# ---------------------------------------------------------------- atomic JSON
def atomic_json(path, obj, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.tmp-%d-%d" % (path, os.getpid(), threading.get_ident())
    try:
        with open(tmp, "w") as f:
            json.dump(obj, f, indent=1, sort_keys=True)
            f.write("\n")
        if mode is not None:
            os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def load_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- preservation of fetched answers
def wrap_answer(endpoint, params, status, http=None, category=None, body=None, now=None):
    """The stored shape of one fetched answer. status is "ok" or "error"."""
    now = now or dt.datetime.now(dt.timezone.utc)
    return {"fetched_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "endpoint": endpoint, "params": params,
            "status": status, "http": http, "category": category, "body": body}


def answer_size(ans, size_fn):
    """A positive number when the answer is a successful, non-empty one; 0.0 for a successful empty one; None for an error or no file."""
    if not isinstance(ans, dict) or ans.get("status") != "ok":
        return None
    try:
        v = size_fn(ans.get("body"))
    except (TypeError, ValueError, AttributeError):
        return None
    return float(v or 0)


EPS = 1e-9


def store_answer(path, new, size_fn, covers=None):
    """Write `new` to `path` without ever destroying a stored non-empty answer.
    Returns one of: "written" (nothing worth keeping was there), "replaced" (new is non-empty and not smaller),
    "kept" (old non-empty answer kept because the new one was empty, smaller or an error; the new one is saved next to it
    as <path>.rejected.json and flagged), "unchanged" (new is an error and the old one is a successful empty answer).
    covers(old_body, new_body), when given, must also be true for a replacement (a finer check than the total size, for example per month)."""
    old = load_json(path)
    old_size = answer_size(old, size_fn)
    new_size = answer_size(new, size_fn)
    if old_size is not None and old_size > EPS:
        if new_size is not None and new_size > EPS and new_size + EPS >= old_size and (covers is None or covers(old.get("body"), new.get("body"))):
            atomic_json(path, new)
            return "replaced"
        reject = dict(new)
        reject["rejected_reason"] = "error" if new_size is None else ("empty" if new_size <= EPS else "smaller")
        reject["kept_size"] = old_size
        atomic_json(path + ".rejected.json", reject)
        return "kept"
    if old_size is not None and new_size is None:
        return "unchanged"  # a successful (empty) answer is better than an error
    atomic_json(path, new)
    return "written"


def rejected_flags(folder):
    """List of {file, reason, kept_size} for every .rejected.json under folder (kept so a human can look)."""
    out = []
    for dp, dn, fn in os.walk(folder):
        dn.sort()
        for f in sorted(fn):
            if f.endswith(".rejected.json"):
                d = load_json(os.path.join(dp, f)) or {}
                out.append({"file": os.path.relpath(os.path.join(dp, f), folder), "reason": d.get("rejected_reason"),
                            "kept_size": d.get("kept_size")})
    return out


# ---------------------------------------------------------------- gh REST (read only)
HTTP_RE = re.compile(r"HTTP (\d{3})")


def categorize_rest(http, text):
    t = (text or "").lower()
    if http in (403, 429) and ("rate limit" in t or "abuse" in t):
        return "rate limit"  # checked first: the message of an unauthenticated limit also contains the word "Authenticated"
    if http == 400:
        return "refused"  # for billing: older than the 24 months the API keeps
    if http in (401, 403, 404) and ("scope" in t or "401" in t or "bad credentials" in t or "auth" in t):
        return "auth"
    if http == 403 and ("rate limit" in t or "abuse" in t):
        return "rate limit"
    if http in (401, 403):
        return "auth"
    if http == 404:
        return "not found"
    if http and http >= 500:
        return "network"
    if any(x in t for x in ("timeout", "timed out", "could not resolve", "connection", "dial tcp", "eof")):
        return "network"
    return "other"


def gh_rest(gh_bin, path, runner=None, timeout=120):
    """GET one REST path through `gh api`. Returns (status, http, category, body): status "ok" with a parsed body, or "error"."""
    cmd = [gh_bin, "api", "-H", "Accept: application/vnd.github+json", "-H", "X-GitHub-Api-Version: 2022-11-28", path]
    try:
        if runner:
            p = runner(cmd)
        else:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        return "error", None, "missing", None
    except subprocess.TimeoutExpired:
        return "error", None, "network", None
    if p.returncode != 0:
        m = HTTP_RE.search(p.stderr or "")
        http = int(m.group(1)) if m else None
        return "error", http, categorize_rest(http, p.stderr), None
    try:
        return "ok", 200, None, json.loads(p.stdout)
    except ValueError:
        return "error", 200, "other", None


def run_limited(jobs, fn, limit=8):
    """Run fn(job) for every job with at most `limit` calls at a time. Results keep the job order."""
    if not jobs:
        return []
    with ThreadPoolExecutor(max_workers=max(1, min(limit, 8))) as ex:
        return list(ex.map(fn, jobs))


# ---------------------------------------------------------------- work sessions
def merge_intervals(iv):
    out = []
    for a, b in sorted(iv):
        if out and a <= out[-1][1]:
            if b > out[-1][1]:
                out[-1][1] = b
        else:
            out.append([a, b])
    return out


def session_intervals(times, gap_min, lead_min):
    """Group distinct sorted event times (epoch seconds) into work sessions: an event joins the session while it is at most
    gap_min minutes after the previous one. Each session runs from lead_min minutes before its first event to its last event.
    Returns merged [start, end] intervals (a lead-in that reaches back into an earlier session merges with it)."""
    ts = sorted(set(times))
    if not ts:
        return []
    sess = []
    a = b = ts[0]
    for t in ts[1:]:
        if t - b <= gap_min * 60:
            b = t
        else:
            sess.append((a, b))
            a = b = t
    sess.append((a, b))
    return merge_intervals([(s - lead_min * 60, e) for s, e in sess])


def clip_hours(intervals, lo, hi):
    """Hours of the merged intervals inside [lo, hi)."""
    tot = 0.0
    for a, b in intervals:
        x, y = max(a, lo), min(b, hi)
        if y > x:
            tot += y - x
    return tot / 3600.0
