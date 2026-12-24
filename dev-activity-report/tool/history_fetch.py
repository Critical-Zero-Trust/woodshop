"""Fetching and preserving the history inputs: Copilot billing answers, GitHub contribution counts and merged-pull-request counts.
Read-only toward GitHub (GET and GraphQL queries through gh). Every answer is stored as received (minus fields not needed), wrapped with
when, where and with which parameters it was fetched. A stored non-empty answer is never replaced by an empty, smaller or failed one
(see hist_common.store_answer); a closed period is never fetched again unless --refresh-all."""
import datetime as dt
import hashlib
import json
import os
import subprocess

import github as G
import hist_common as H
import weeks as W

PREMIUM = "users/%s/settings/billing/premium_request/usage"
USAGE = "users/%s/settings/billing/usage"
PREMIUM_EP = "users/<login>/settings/billing/premium_request/usage"
USAGE_EP = "users/<login>/settings/billing/usage"

KEEP_FIELDS = ("date", "product", "sku", "model", "unitType", "pricePerUnit", "grossQuantity", "grossAmount", "discountQuantity",
               "discountAmount", "netQuantity", "netAmount", "quantity")

CONTRIB_QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) { contributionsCollection(from: $from, to: $to) {
    totalCommitContributions restrictedContributionsCount
    commitContributionsByRepository(maxRepositories: 100) { repository { nameWithOwner } contributions { totalCount } }
  } }
}
"""


# ---------------------------------------------------------------- sizes (how much data an answer holds)
def _num(x):
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def billing_size(body):
    items = (body or {}).get("usageItems") or []
    return sum(_num(it.get("grossQuantity", it.get("quantity"))) for it in items) + 0.001 * len(items)


def qty_sum(body):
    """Pure quantity of an answer (no item-count bonus)."""
    return sum(_num(it.get("grossQuantity", it.get("quantity"))) for it in (body or {}).get("usageItems") or [])


def copilot_by_month(body):
    """{month: Copilot premium-request quantity} of a yearly usage answer; other products are ignored."""
    res = {}
    for it in (body or {}).get("usageItems") or []:
        if isinstance(it, dict) and copilot_item(it):
            k = str(it.get("date") or "")[:7]
            res[k] = res.get(k, 0.0) + _num(it.get("quantity", it.get("grossQuantity")))
    return res


def usage_size(body):
    """Size of a yearly usage answer: its Copilot premium-request lines only (Actions, Packages and so on do not count)."""
    return sum(copilot_by_month(body).values())


def usage_covers(old, new):
    """A new yearly usage answer may replace the stored one only if no month holds less Copilot data than before."""
    o, n = copilot_by_month(old), copilot_by_month(new)
    return all(n.get(k, 0.0) + 1e-9 >= v for k, v in o.items())


def contrib_size(body):
    return _num((body or {}).get("total_commits")) + _num((body or {}).get("restricted"))


def count_size(body):
    return _num((body or {}).get("count"))


# ---------------------------------------------------------------- billing
def slim(body):
    """Keep only the fields the analysis uses (drops organisation and repository names that some items carry)."""
    items = []
    for it in (body or {}).get("usageItems") or []:
        if isinstance(it, dict):
            items.append({k: it[k] for k in KEEP_FIELDS if k in it})
    return {"usageItems": items}


def billing_paths(out):
    return os.path.join(out, "history", "raw", "billing")


def _bfile(out, name):
    return os.path.join(billing_paths(out), name + ".json")


def job_name(kind, y, m=None, d=None):
    if kind == "premium":
        return "premium-%04d-%02d" % (y, m) + ("-%02d" % d if d else "")
    if kind == "premium_year":
        return "premium-%04d" % y
    return "usage-%04d" % y


def job_path_params(kind, login, y, m=None, d=None):
    params = {"year": y}
    if m:
        params["month"] = m
    if d:
        params["day"] = d
    base = (USAGE if kind == "usage_year" else PREMIUM) % login
    return base + "?" + "&".join("%s=%s" % (k, v) for k, v in params.items()), params


def stored_ok(path):
    a = H.load_json(path)
    return a if isinstance(a, dict) and a.get("status") == "ok" else None


CLOSE_GRACE_DAYS = 3


def must_fetch(path, recent, refresh_all, period_end=None):
    """False for a closed period that is already stored (a successful answer, or an answer that the API refuses for age).
    A period counts as closed only if the stored answer was fetched after the period ended (3 days allowed): an answer first stored
    part-way through a month is fetched again."""
    if refresh_all or recent:
        return True
    a = H.load_json(path)
    if not isinstance(a, dict):
        return True
    if a.get("status") == "ok":
        if period_end is not None:
            try:
                got = dt.datetime.strptime(a.get("fetched_at", ""), "%Y-%m-%dT%H:%M:%SZ").date()
            except ValueError:
                return True
            if got < period_end + dt.timedelta(days=CLOSE_GRACE_DAYS):
                return True
        return False
    return a.get("category") != "refused"


def fetch_one(gh_bin, out, kind, login, y, m, d, runner, now):
    name = job_name(kind, y, m, d)
    path, params = job_path_params(kind, login, y, m, d)
    st, http, cat, body = H.gh_rest(gh_bin, path, runner)
    ep = (USAGE_EP if kind == "usage_year" else PREMIUM_EP)
    ans = H.wrap_answer(ep, params, st, http, cat, slim(body) if st == "ok" else None, now)
    if kind == "usage_year":
        action = H.store_answer(_bfile(out, name), ans, usage_size, usage_covers)
    else:
        action = H.store_answer(_bfile(out, name), ans, billing_size)
    return {"name": name, "status": st, "category": cat, "action": action}


def fetch_billing(cfg, out, gh_bin, login, today, refresh_all=False, runner=None, now=None, light=False):
    """Fetch the billing answers: monthly (every month the API still keeps, up to the current one), yearly (both sources) and daily
    (months that have any requests). Returns {"calls": n, "unavailable": category or None, "errors": {...}, "notes": [...]}.
    The current and previous month, and the current year, are always fetched again. At most 8 calls run at a time.
    light=True (the weekly run) fetches only the current and previous month and their year, plus their days."""
    bc = cfg["history"]["billing"]
    limit = min(8, int(bc.get("parallel", 8)))
    cur = H.month_key(today.year, today.month)
    prev = H.prev_month(cur)
    first = cur
    for _ in range(int(bc.get("window_months", 24))):
        first = H.prev_month(first)
    months = H.month_range(first, cur)
    res = {"calls": 0, "unavailable": None, "errors": {}, "notes": []}
    calls = []

    def run(job):
        kind, y, m, d = job
        r = fetch_one(gh_bin, out, kind, login, y, m, d, runner, now)
        calls.append(r)
        return r

    def note(rs):
        for r in rs:
            if r["status"] != "ok":
                res["errors"][r["name"]] = r["category"]
    # probe: the current month first, alone. If the sign-in cannot reach billing at all, stop instead of repeating the failure.
    y, m = H.parse_month(cur)
    r0 = run(("premium", y, m, None))
    note([r0])
    if r0["status"] != "ok" and r0["category"] in ("auth", "missing", "network", "rate limit"):
        res["unavailable"] = r0["category"]
        res["calls"] = len(calls)
        return res
    jobs = []
    if light:
        months = [mo for mo in months if mo >= prev]
    for mo in months:
        y, m = H.parse_month(mo)
        if mo == cur:
            continue
        if must_fetch(_bfile(out, job_name("premium", y, m)), mo >= prev, refresh_all, dt.date(y, m, H.days_in_month(mo))):
            jobs.append(("premium", y, m, None))
    years = sorted({H.parse_month(mo)[0] for mo in months})
    for yy in years:
        recent = yy >= H.parse_month(prev)[0]
        for kind in ("premium_year", "usage_year"):
            if must_fetch(_bfile(out, job_name(kind, yy)), recent, refresh_all, dt.date(yy, 12, 31)):
                jobs.append((kind, yy, None, None))
    note(H.run_limited(jobs, run, limit))
    # daily: months whose stored monthly answer holds requests
    djobs = []
    for mo in months:
        y, m = H.parse_month(mo)
        a = stored_ok(_bfile(out, job_name("premium", y, m)))
        if not a or qty_sum(a["body"]) <= 0:
            continue
        for d in range(1, H.days_in_month(mo) + 1):
            if dt.date(y, m, d) > today:
                break
            if must_fetch(_bfile(out, job_name("premium", y, m, d)), mo >= prev, refresh_all, dt.date(y, m, d)):
                djobs.append(("premium", y, m, d))
    note(H.run_limited(djobs, run, limit))
    res["calls"] = len(calls)
    if any(c == "refused" for c in res["errors"].values()):
        res["notes"].append("The API refused some periods (older than it keeps); stored answers, if any, are used.")
    # a refused (too old) answer is expected, not a failure
    res["errors"] = {k: v for k, v in res["errors"].items() if v != "refused"}
    return res


def recorded_size(body):
    return sum(_num(m.get("requests")) for m in (body or {}).get("months", []))


def _opt_float(v, what):
    if v is None:
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError("%s must be a number" % what)
    if x < 0 or x != x:
        raise ValueError("%s must not be negative" % what)
    return x


def import_recorded(out, path, now=None):
    """Store figures read elsewhere (a file written by hand) as their own answer with its provenance. They have the lowest priority:
    any non-empty API answer for a month wins. Each distinct file gets its own stored name (observed date plus a short hash of its months),
    so a second file never replaces the first; the months merge when read (see recorded_by_month). A missing amount stays null, not 0.
    Returns (months stored, action). Raises ValueError, with a plain message, for a file that is not in the format."""
    try:
        with open(path) as f:
            d = json.load(f)
    except (OSError, ValueError) as ex:
        raise ValueError("cannot read the file as JSON (%s)" % type(ex).__name__)
    if not isinstance(d, dict):
        raise ValueError("expected a JSON object with observed and months, not a list or a value")
    months = d.get("months")
    obs = d.get("observed")
    if not isinstance(months, list) or not months or not obs:
        raise ValueError("expected a JSON object with observed (YYYY-MM-DD) and a non-empty months list")
    try:
        od = dt.date.fromisoformat(str(obs))
    except ValueError:
        raise ValueError("observed must be a date written YYYY-MM-DD, not %r" % str(obs)[:20])
    if od > dt.datetime.now(dt.timezone.utc).date() + dt.timedelta(days=1):
        raise ValueError("observed is in the future")
    clean = {}
    for m in months:
        if not isinstance(m, dict) or "month" not in m:
            raise ValueError("every entry of months needs a month (YYYY-MM)")
        H.parse_month(str(m["month"]))
        if "requests" not in m or m["requests"] is None:
            raise ValueError("month %s has no requests figure" % m["month"])
        clean[m["month"]] = {"month": m["month"], "requests": _opt_float(m["requests"], "requests"), "gross_usd": _opt_float(m.get("gross_usd"), "gross_usd"),
                             "net_usd": _opt_float(m.get("net_usd"), "net_usd"), "by_model": m.get("by_model") if isinstance(m.get("by_model"), dict) else None}
    ms = [clean[k] for k in sorted(clean)]
    body = {"observed": od.isoformat(), "source": str(d.get("source") or ""), "months": ms}
    h = hashlib.sha256(json.dumps(ms, sort_keys=True).encode()).hexdigest()[:8]
    ans = H.wrap_answer("recorded by hand", {"observed": body["observed"]}, "ok", None, None, body, now)
    action = H.store_answer(_bfile(out, "recorded-%s-%s" % (body["observed"], h)), ans, recorded_size)
    return len(ms), action


def recorded_by_month(out):
    """month -> recorded figures merged over every recorded file: a non-zero figure always beats a recorded zero; among non-zero figures
    (or among zeros) the latest observation wins."""
    res = {}
    d = billing_paths(out)
    if not os.path.isdir(d):
        return res
    for fn in sorted(os.listdir(d)):
        if fn.startswith("recorded-") and fn.endswith(".json") and not fn.endswith(".rejected.json"):
            a = stored_ok(os.path.join(d, fn))
            if not a:
                continue
            for m in a["body"]["months"]:
                new = dict(m, observed=a["body"]["observed"], source=a["body"].get("source"))
                cur = res.get(m["month"])
                if cur is not None and (_num(cur["requests"]) > 0 and not _num(new["requests"]) > 0):
                    continue
                if cur is not None and (_num(new["requests"]) > 0) == (_num(cur["requests"]) > 0) and new["observed"] < cur["observed"]:
                    continue
                res[m["month"]] = new
    return res


def copilot_item(it):
    """True for a Copilot premium-request line of the yearly usage report."""
    prod = str(it.get("product") or "").lower()
    sku = str(it.get("sku") or "").lower()
    return prod == "copilot" and "premium" in sku


def month_from_billing(out, mo, recorded=None):
    """The stored billing answers for one month, reduced: dict with source, requests, gross, net, by_model, days (set or None)
    and flags, or None when nothing usable is stored. Does not decide zero versus not available (the analysis does)."""
    y, m = H.parse_month(mo)
    m_ans = stored_ok(_bfile(out, job_name("premium", y, m)))
    u_ans = stored_ok(_bfile(out, job_name("usage_year", y)))
    res = {"monthly_ok": m_ans is not None, "yearly_ok": u_ans is not None, "monthly": None, "yearly": None,
           "recorded": (recorded or {}).get(mo)}
    if m_ans:
        items = m_ans["body"].get("usageItems") or []
        by_model = {}
        for it in items:
            by_model[it.get("model") or "unknown"] = by_model.get(it.get("model") or "unknown", 0.0) + _num(it.get("grossQuantity", it.get("quantity")))
        days = set()
        daily = {}
        have_day = False
        for d in range(1, H.days_in_month(mo) + 1):
            da = stored_ok(_bfile(out, job_name("premium", y, m, d)))
            if da:
                have_day = True
                dkey = "%s-%02d" % (mo, d)
                ditems = da["body"].get("usageItems") or []
                dby = {}
                for it in ditems:
                    dby[it.get("model") or "unknown"] = dby.get(it.get("model") or "unknown", 0.0) + _num(it.get("grossQuantity", it.get("quantity")))
                daily[dkey] = {"requests": qty_sum(da["body"]), "gross": sum(_num(it.get("grossAmount")) for it in ditems),
                               "net": sum(_num(it.get("netAmount")) for it in ditems), "by_model": dby}
                if qty_sum(da["body"]) > 0:
                    days.add(dkey)
        res["monthly"] = {"requests": sum(_num(it.get("grossQuantity", it.get("quantity"))) for it in items),
                          "gross": sum(_num(it.get("grossAmount")) for it in items),
                          "net": sum(_num(it.get("netAmount")) for it in items),
                          "by_model": {k: round(v, 6) for k, v in sorted(by_model.items())},
                          "days": days if have_day else None, "daily": daily if have_day else None}
    if u_ans:
        q = g = n = 0.0
        days = set()
        daily = {}
        for it in u_ans["body"].get("usageItems") or []:
            if not copilot_item(it) or str(it.get("date") or "")[:7] != mo:
                continue
            qq = _num(it.get("quantity"))
            q += qq
            g += _num(it.get("grossAmount"))
            n += _num(it.get("netAmount"))
            if qq > 0:
                days.add(str(it["date"])[:10])
            dd = daily.setdefault(str(it.get("date") or "")[:10], {"requests": 0.0, "gross": 0.0, "net": 0.0, "by_model": {}})
            dd["requests"] += qq
            dd["gross"] += _num(it.get("grossAmount"))
            dd["net"] += _num(it.get("netAmount"))
        res["yearly"] = {"requests": q, "gross": g, "net": n, "days": days, "daily": daily}
    return res


# ---------------------------------------------------------------- sign-in scopes
def token_scopes(gh_bin, runner=None):
    """The OAuth scopes of the gh sign-in from the X-Oauth-Scopes response header (GET /user). None when they cannot be told
    (no header, a failed call): then nothing is assumed."""
    cmd = [gh_bin, "api", "-i", "user"]
    try:
        p = runner(cmd) if runner else subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    for ln in (p.stdout or "").splitlines():
        if ln.lower().startswith("x-oauth-scopes:"):
            return {s.strip() for s in ln.split(":", 1)[1].split(",") if s.strip()}
    return None


def lacks_user_scope(scopes):
    """True when the scopes are known and include neither user nor read:user. Contribution counts then leave out private work silently."""
    return scopes is not None and not ({"user", "read:user"} & set(scopes))


# ---------------------------------------------------------------- GitHub counts
def gh_dir(out):
    return os.path.join(out, "history", "raw", "github")


def is_limited(a):
    """A stored contribution answer fetched without the user scope. An answer stored before scopes were recorded (no marker) is treated as limited."""
    return bool(a.get("limited", True))


def contrib_job(gh_bin, out, login, mo, tz, end_date, scope, gql, now, limited=False):
    b = H.month_bounds(mo, tz, end_date)
    a = dt.datetime.fromtimestamp(b[0], tz)
    z = dt.datetime.fromtimestamp(b[1], tz) - dt.timedelta(seconds=1)
    out_res = {"name": "contrib-" + mo, "status": "ok", "category": None}
    try:
        d = gql(CONTRIB_QUERY, {"login": login, "from": a.isoformat(timespec="seconds"), "to": z.isoformat(timespec="seconds")})
        cc = d["user"]["contributionsCollection"]
        nodes = cc["commitContributionsByRepository"] or []
        total = int(cc["totalCommitContributions"])
        in_scope = {}
        for n in nodes:
            full = n["repository"]["nameWithOwner"]
            if full in scope:
                in_scope[full] = int(n["contributions"]["totalCount"])
        ins = sum(in_scope.values())
        body = {"total_commits": total, "in_scope_commits": ins, "outside_scope_commits": total - ins,
                "restricted": int(cc["restrictedContributionsCount"]), "in_scope_by_repo": in_scope,
                "repos_listed": len(nodes), "truncated": len(nodes) >= 100}
        ans = H.wrap_answer("graphql contributionsCollection", {"month": mo}, "ok", 200, None, body, now)
    except (G.GhError, KeyError, TypeError, ValueError) as ex:
        cat = ex.category if isinstance(ex, G.GhError) else "other"
        ans = H.wrap_answer("graphql contributionsCollection", {"month": mo}, "error", None, cat, None, now)
        out_res.update(status="error", category=cat)
    path = os.path.join(gh_dir(out), "contrib-%s.json" % mo)
    old = H.load_json(path)
    ans["limited"] = bool(limited)  # True: the answer leaves out private work and is kept only until a full one can replace it
    if ans["status"] == "ok" and limited:
        if isinstance(old, dict) and old.get("status") == "ok" and not is_limited(old):
            out_res["action"] = "kept"  # a full answer is stored: a limited one never replaces it
            return out_res
        H.atomic_json(path, ans)
        out_res["action"] = "written"
    elif ans["status"] == "ok" and isinstance(old, dict) and is_limited(old):
        H.atomic_json(path, ans)  # a full answer replaces a limited one even when it is smaller
        out_res["action"] = "replaced"
    else:
        out_res["action"] = H.store_answer(path, ans, contrib_size)
    return out_res


MERGED = """
query($q: String!, $after: String) { search(query: $q, type: ISSUE, first: 100, after: $after) {
  issueCount pageInfo { hasNextPage endCursor } nodes { ... on PullRequest { mergedAt } } } }
"""


def merged_answer(q, gql):
    """{"count": n, "merged_at": [time, ...]}. The times are left out when GitHub did not give one for every pull request."""
    times, after, n = [], None, 0
    while True:
        s = gql(MERGED, {"q": q, "after": after})["search"]
        n = int(s["issueCount"])
        times += [x["mergedAt"] for x in s.get("nodes") or [] if x and x.get("mergedAt")]
        page = s.get("pageInfo") or {}
        if not page.get("hasNextPage"):
            break
        after = page["endCursor"]
    return {"count": n, "merged_at": sorted(times)} if len(times) == n else {"count": n}


def lacks_times(a):
    """A stored count from before the merge times were kept."""
    b = (a or {}).get("body") or {}
    return bool(b.get("count")) and "merged_at" not in b


def prs_job(out, login, mo, tz, end_date, gql, now):
    b = H.month_bounds(mo, tz, end_date)
    a = dt.datetime.fromtimestamp(b[0], tz)
    z = dt.datetime.fromtimestamp(b[1], tz) - dt.timedelta(seconds=1)
    q = "is:pr author:%s is:merged merged:%s" % (login, G._rng(a, z))
    res = {"name": "prs-" + mo, "status": "ok", "category": None}
    try:
        body = merged_answer(q, gql)
        ans = H.wrap_answer("graphql search issueCount", {"month": mo, "query": "is:pr author:<login> is:merged merged:<month>"}, "ok", 200, None, body, now)
    except (G.GhError, KeyError, TypeError, ValueError) as ex:
        cat = ex.category if isinstance(ex, G.GhError) else "other"
        ans = H.wrap_answer("graphql search issueCount", {"month": mo}, "error", None, cat, None, now)
        res.update(status="error", category=cat)
    res["action"] = H.store_answer(os.path.join(gh_dir(out), "prs-%s.json" % mo), ans, count_size)
    return res


def fetch_github_counts(cfg, out, gh_bin, login, tz, months, today, scope, refresh_all=False, gql=None, now=None, limited=False):
    """Monthly contribution counts (split in scope / outside scope; outside scope is a count only) and merged pull-request counts."""
    if gql is None:
        gql = lambda q, v: G.gh_graphql(q, v, gh_bin=gh_bin, retries=cfg.get("gh_retries", 3), backoff=cfg.get("gh_backoff_s", [2, 6]))
    end = H.history_end(cfg)
    cur = H.month_key(today.year, today.month)
    prev = H.prev_month(cur)
    jobs = []
    for mo in months:
        recent = mo >= prev
        for kind in ("contrib", "prs"):
            p = os.path.join(gh_dir(out), "%s-%s.json" % (kind, mo))
            a = H.load_json(p)
            if kind == "contrib" and isinstance(a, dict) and a.get("status") == "ok" and is_limited(a) and not limited:
                jobs.append((kind, mo))  # a full answer is possible now
            elif kind == "contrib" and isinstance(a, dict) and a.get("status") == "ok" and is_limited(a) and limited and not (recent or refresh_all):
                continue  # still limited: asking again gives the same partial answer
            elif must_fetch(p, recent, refresh_all) or (kind == "prs" and lacks_times(a)):
                jobs.append((kind, mo))

    def run(job):
        kind, mo = job
        if kind == "contrib":
            return contrib_job(gh_bin, out, login, mo, tz, end, scope, gql, now, limited)
        return prs_job(out, login, mo, tz, end, gql, now)
    rs = H.run_limited(jobs, run, 4)
    errors = {}
    for r in rs:
        if r["status"] != "ok":
            errors[r["name"]] = r["category"]
    return {"calls": len(jobs), "errors": errors}
