"""Merged-pull-request data through the gh CLI (GraphQL search). Read-only. Failure is reported, never hidden."""
import datetime as dt
import json
import os
import shutil
import subprocess
import re
import time

import weeks as W

PR_FIELDS = """
id number title createdAt mergedAt additions deletions changedFiles
repository { nameWithOwner }
files(first: %d) { pageInfo { hasNextPage endCursor } nodes { path additions deletions } }
"""

SEARCH = """
query($q: String!, $after: String) {
  search(query: $q, type: ISSUE, first: %d, after: $after) {
    issueCount
    pageInfo { hasNextPage endCursor }
    nodes { ... on PullRequest { %s } }
  }
}
"""

COUNT = """
query($q: String!) { search(query: $q, type: ISSUE, first: 1) { issueCount } }
"""

MORE_FILES = """
query($id: ID!, $after: String) {
  node(id: $id) { ... on PullRequest {
    files(first: 100, after: $after) { pageInfo { hasNextPage endCursor } nodes { path additions deletions } }
  } }
}
"""


EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")
AT_DOMAIN_RE = re.compile(r"@(?=[A-Za-z0-9-]+\.[A-Za-z]{2,})")


def scrub(s):
    """Titles and paths come from GitHub and may contain addresses: e-mail addresses become [email], and any other
    @ directly in front of a domain-like word (an icon name ending in 2x.png, for example) becomes (at), so no stored file holds one."""
    if not isinstance(s, str):
        return s
    return AT_DOMAIN_RE.sub("(at)", EMAIL_RE.sub("[email]", s))


def scrub_path(s):
    """File paths: only the @-in-front-of-a-domain-like-word is changed, never turned into [email]."""
    return AT_DOMAIN_RE.sub("(at)", s) if isinstance(s, str) else s


def scrub_raw(raw):
    for p in raw.get("prs", []):
        p["title"] = scrub(p.get("title"))
        for f in p.get("files", []):
            f["path"] = scrub_path(f.get("path"))
    return raw


class GhError(Exception):
    """category is one of: missing, auth, network, rate limit, other. Raw text is kept off the page."""

    def __init__(self, msg, category="other"):
        Exception.__init__(self, msg)
        self.category = category


def categorize(text):
    t = (text or "").lower()
    if "no such file" in t or "not found: gh" in t or "cannot find gh" in t:
        return "missing"
    if "rate limit" in t or "secondary rate" in t or "abuse" in t:
        return "rate limit"
    if "auth" in t or "401" in t or "bad credentials" in t or "gh auth login" in t or "token" in t:
        return "auth"
    if any(x in t for x in ("timeout", "timed out", "could not resolve", "connection", "network", "dial tcp", "eof", "502", "503", "504")):
        return "network"
    return "other"


def resolve_gh(cfg):
    """gh by absolute path from config candidates, then PATH. Raises GhError(missing)."""
    for c in cfg.get("gh_path", []):
        if os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    w = shutil.which("gh")
    if w:
        return w
    raise GhError("gh not found", "missing")


def _run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except FileNotFoundError:
        raise GhError("gh not found", "missing")
    except subprocess.TimeoutExpired:
        raise GhError("gh timed out", "network")


def gh_graphql(query, variables, runner=None, gh_bin="gh", retries=3, backoff=(2, 6), sleep=time.sleep):
    cmd = [gh_bin, "api", "graphql", "-f", "query=" + query]
    for k, v in variables.items():
        if v is not None:
            cmd += ["-f", "%s=%s" % (k, v)]
    run = runner or _run
    last = None
    for attempt in range(max(1, retries)):
        try:
            p = run(cmd)
            if p.returncode != 0:
                raise GhError((p.stderr or "gh failed")[-300:], categorize(p.stderr))
            try:
                d = json.loads(p.stdout)
            except ValueError:
                raise GhError("gh returned non-JSON output", "other")
            if d.get("errors"):
                m = str(d["errors"][0].get("message", "graphql error"))
                raise GhError(m[:200], categorize(m))
            return d["data"]
        except GhError as ex:
            last = ex
            if ex.category == "missing":
                break
            if attempt + 1 < retries:
                sleep(backoff[min(attempt, len(backoff) - 1)])
    raise last


def login(cfg, gh_bin="gh", runner=None):
    if cfg["github"].get("login"):
        return cfg["github"]["login"]
    p = (runner or _run)([gh_bin, "api", "user", "--jq", ".login"])
    if p.returncode != 0 or not p.stdout.strip():
        raise GhError("cannot determine GitHub login", categorize(p.stderr))
    return p.stdout.strip()


def _rng(a, b):
    return "%s..%s" % (a.isoformat(timespec="seconds"), b.isoformat(timespec="seconds"))


def fetch_week(label, cfg, tz, gql=None, user=None, today=None):
    """Raw GitHub data for the week: merged PRs with their file lists (path, additions, deletions), counts of PRs
    created and closed unmerged. Raises GhError on failure. Classification is done later, from this raw data."""
    if gql is None:
        gh_bin = resolve_gh(cfg)
        gql = lambda q, v: gh_graphql(q, v, gh_bin=gh_bin, retries=cfg.get("gh_retries", 3), backoff=cfg.get("gh_backoff_s", [2, 6]))
        user = user or login(cfg, gh_bin)
    user = user or login(cfg)
    ps = int(cfg["github"]["page_size"])
    nf = int(cfg["github"]["files_per_pr"])
    prs = {}
    notes = []
    for day, a, b in W.day_ranges(label, tz):
        q = "is:pr author:%s is:merged merged:%s" % (user, _rng(a, b - dt.timedelta(seconds=1)))
        after = None
        while True:
            d = gql(SEARCH % (ps, PR_FIELDS % nf), {"q": q, "after": after})["search"]
            if d["issueCount"] >= 1000:
                notes.append("day %s has %d merged PRs, GitHub search shows at most 1000" % (day, d["issueCount"]))
            for n in d["nodes"]:
                if not n:
                    continue
                files = list(n["files"]["nodes"])
                pi = n["files"]["pageInfo"]
                while pi["hasNextPage"]:
                    more = gql(MORE_FILES, {"id": n["id"], "after": pi["endCursor"]})["node"]["files"]
                    files += more["nodes"]
                    pi = more["pageInfo"]
                prs[n["id"]] = {
                    "number": n["number"], "title": scrub(n["title"]), "repo": n["repository"]["nameWithOwner"],
                    "createdAt": n["createdAt"], "mergedAt": n["mergedAt"], "additions": n["additions"],
                    "deletions": n["deletions"], "changedFiles": n["changedFiles"], "file_count_read": len(files),
                    "files": [{"path": scrub_path(f["path"]), "additions": f["additions"], "deletions": f["deletions"]} for f in files],
                }
            if not d["pageInfo"]["hasNextPage"]:
                break
            after = d["pageInfo"]["endCursor"]
    a0 = W.week_bounds(label, tz)
    first = dt.datetime.fromtimestamp(a0[0], tz)
    last = dt.datetime.fromtimestamp(a0[1], tz) - dt.timedelta(seconds=1)
    created = gql(COUNT, {"q": "is:pr author:%s created:%s" % (user, _rng(first, last))})["search"]["issueCount"]
    closed_un = gql(COUNT, {"q": "is:pr author:%s is:closed is:unmerged closed:%s" % (user, _rng(first, last))})["search"]["issueCount"]
    out = sorted(prs.values(), key=lambda p: p["mergedAt"] or "")
    return {"prs": out, "created": created, "closed_unmerged": closed_un, "notes": notes,
            "fetched": (today or dt.date.today()).isoformat()}


def cache_path(out, label):
    return os.path.join(out, "github", label + ".json")


def load_cache(out, label):
    p = cache_path(out, label)
    if not os.path.exists(p):
        return None
    try:
        with open(p) as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return None
    before = json.dumps(raw, sort_keys=True)
    raw = scrub_raw(raw)
    if json.dumps(raw, sort_keys=True) != before:  # an older cache written before scrubbing existed: fix it on disk
        tmp = "%s.tmp-%d" % (p, os.getpid())
        with open(tmp, "w") as f:
            json.dump(raw, f, indent=1)
            f.write("\n")
        os.replace(tmp, p)
    return raw
