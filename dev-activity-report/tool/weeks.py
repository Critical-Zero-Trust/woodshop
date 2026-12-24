"""ISO week and local-time helpers. Weeks run Monday 00:00 to next Monday 00:00 in the configured zone."""
import datetime as dt
import re
from zoneinfo import ZoneInfo

WEEK_RE = re.compile(r"^(\d{4})-W(\d{2})$")


def parse_week(s):
    m = WEEK_RE.match(s)
    if not m:
        raise ValueError("bad week %r, expected YYYY-Www" % s)
    y, w = int(m.group(1)), int(m.group(2))
    dt.date.fromisocalendar(y, w, 1)  # validates
    return y, w


def week_label(y, w):
    return "%04d-W%02d" % (y, w)


def week_monday(label):
    y, w = parse_week(label)
    return dt.date.fromisocalendar(y, w, 1)


def week_bounds(label, tz):
    """Return (start_epoch, end_epoch) of the week in zone tz (a ZoneInfo). Length is 167, 168 or 169 hours."""
    mon = week_monday(label)
    a = dt.datetime(mon.year, mon.month, mon.day, tzinfo=tz)
    nxt = mon + dt.timedelta(days=7)
    b = dt.datetime(nxt.year, nxt.month, nxt.day, tzinfo=tz)
    return a.timestamp(), b.timestamp()


def week_hours(label, tz):
    a, b = week_bounds(label, tz)
    return (b - a) / 3600.0


def week_of_epoch(ts, tz):
    d = dt.datetime.fromtimestamp(ts, tz).date().isocalendar()
    return week_label(d[0], d[1])


def day_of_epoch(ts, tz):
    return dt.datetime.fromtimestamp(ts, tz).date().isoformat()


def next_week(label):
    return week_label(*dt.date.fromisocalendar(*parse_week(label), 1).__add__(dt.timedelta(days=7)).isocalendar()[:2])


def week_range(a, b):
    """Inclusive list of week labels a..b."""
    out = []
    cur = a
    while cur <= b:
        out.append(cur)
        cur = next_week(cur)
    return out


def week_number(label, first_week):
    """The report's week number: 1 for first_week, then one more for every calendar week, with or without activity."""
    n = (week_monday(label) - week_monday(first_week)).days // 7 + 1
    if n < 1:
        raise ValueError("week %s is before week 1 (%s)" % (label, first_week))
    return n


def label_of_number(n, first_week):
    if n < 1:
        raise ValueError("week numbers start at 1")
    return week_label(*(week_monday(first_week) + dt.timedelta(days=7 * (n - 1))).isocalendar()[:2])


def resolve_week(text, first_week):
    """A week given as a report number (268) or as a calendar label (2026-W51); returns the calendar label."""
    if re.match(r"^\d{1,4}$", text):
        return label_of_number(int(text), first_week)
    parse_week(text)
    return text


def last_complete_week(tz, now=None):
    now = now or dt.datetime.now(tz)
    mon = now.date() - dt.timedelta(days=now.date().weekday())
    prev = mon - dt.timedelta(days=7)
    iso = prev.isocalendar()
    return week_label(iso[0], iso[1])


def day_ranges(label, tz):
    """List of (date_iso, start_dt, end_dt) local days of the week, for GitHub day-split queries."""
    mon = week_monday(label)
    out = []
    for i in range(7):
        d = mon + dt.timedelta(days=i)
        a = dt.datetime(d.year, d.month, d.day, tzinfo=tz)
        n = d + dt.timedelta(days=1)
        b = dt.datetime(n.year, n.month, n.day, tzinfo=tz)
        out.append((d.isoformat(), a, b))
    return out


def parse_ts(s):
    """ISO-8601 UTC string like 2026-12-07T14:03:11.123Z to epoch seconds, or None."""
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        return dt.datetime.fromisoformat(s).timestamp()
    except Exception:
        return None
