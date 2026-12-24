"""Issue counts (not pull requests) through the gh CLI, GraphQL, read-only. Only numbers, dates and two yes/no flags are kept:
no titles, no logins."""
import datetime as dt
import json
import os

import github as G
import weeks as W

QUERY = """
query($owner: String!, $name: String!, $after: String, $since: DateTime) {
  repository(owner: $owner, name: $name) {
    issues(first: 100, after: $after, orderBy: {field: UPDATED_AT, direction: ASC}, filterBy: {since: $since}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number createdAt closedAt updatedAt
        author { login }
        timelineItems(last: 1, itemTypes: [CLOSED_EVENT]) { nodes { ... on ClosedEvent { actor { login } } } }
      }
    }
  }
}
"""


def cache_path(out, full):
    return os.path.join(out, "issues", full.replace("/", "__") + ".json")


def load_cache(out, full):
    try:
        with open(cache_path(out, full)) as f:
            d = json.load(f)
        if isinstance(d.get("issues"), dict):
            return d
    except (OSError, ValueError):
        pass
    return {"updated_max": None, "issues": {}, "fetched": None}


def _same(a, b):
    return bool(a) and bool(b) and a.lower() == b.lower()


def fetch(full, owner_login, cache, gql):
    """Fetch all issues the first time, then only those updated since the newest stored update. Returns a new cache dict.
    Raises G.GhError. Each stored issue: [createdAt, closedAt or None, author_is_owner, closer_is_owner]."""
    owner, name = full.split("/")
    issues = dict(cache["issues"])
    since = cache.get("updated_max")
    newest = since
    after = None
    while True:
        d = gql(QUERY, {"owner": owner, "name": name, "after": after, "since": since})["repository"]["issues"]
        for n in d["nodes"]:
            if not n:
                continue
            closer = None
            tn = (n.get("timelineItems") or {}).get("nodes") or []
            if tn and tn[-1]:
                closer = ((tn[-1].get("actor") or {}).get("login"))
            author = (n.get("author") or {}).get("login")
            closed = n.get("closedAt")
            issues[str(n["number"])] = [n["createdAt"], closed, _same(author, owner_login),
                                        _same(closer, owner_login) if closed else False]
            if n.get("updatedAt") and (newest is None or n["updatedAt"] > newest):
                newest = n["updatedAt"]
        if not d["pageInfo"]["hasNextPage"]:
            break
        after = d["pageInfo"]["endCursor"]
    return {"updated_max": newest, "issues": issues, "fetched": dt.date.today().isoformat()}


def week_counts(cache, labels, tz):
    """label -> {created: {owner, all}, closed: {owner, all}} from the cached issues."""
    res = {l: {"created": {"owner": 0, "all": 0}, "closed": {"owner": 0, "all": 0}} for l in labels}
    for created, closed, a_own, c_own in cache["issues"].values():
        t = W.parse_ts(created)
        if t is not None:
            l = W.week_of_epoch(t, tz)
            if l in res:
                res[l]["created"]["all"] += 1
                res[l]["created"]["owner"] += 1 if a_own else 0
        if closed:
            t = W.parse_ts(closed)
            if t is not None:
                l = W.week_of_epoch(t, tz)
                if l in res:
                    res[l]["closed"]["all"] += 1
                    res[l]["closed"]["owner"] += 1 if c_own else 0
    return res
