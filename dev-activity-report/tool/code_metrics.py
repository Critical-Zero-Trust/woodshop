"""Gather the code and issue measures for every repository and turn them into one block per week.
Read-only toward GitHub (gh repo list, GraphQL queries, git clone and fetch). A repository that cannot be read is
reported as stale or missing, never as zero."""
import datetime as dt
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import github as G
import issues as I
import repos as R
import weeks as W

OK_GIT = ("fresh", "stale", "cached", "empty")
OK_ISSUES = ("fresh", "stale", "cached")


def _atomic(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.tmp-%d" % (path, os.getpid())
    try:
        with open(tmp, "w") as f:
            json.dump(obj, f, separators=(",", ":"))
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def group_of(name, cr):
    for g, names in cr.get("groups", {}).items():
        if name in names:
            return g
    return "other"


def _gh_json(gh_bin, args):
    p = G._run([gh_bin] + args)
    if p.returncode != 0:
        raise G.GhError((p.stderr or "gh failed")[-200:], G.categorize(p.stderr))
    try:
        return json.loads(p.stdout)
    except ValueError:
        raise G.GhError("gh returned non-JSON output", "other")


def _load_list(out):
    try:
        with open(os.path.join(out, "code", "repos.json")) as f:
            v = json.load(f)
        return v if isinstance(v, list) else None
    except (OSError, ValueError):
        return None


def _excluded(full, cr):
    ex = cr.get("exclude", [])
    return full in ex or full.split("/")[1] in ex


def discover(cfg, gh_bin, out, refresh=True):
    """Repositories to measure. Every non-fork repository of the configured owner, found at run time, plus the extra ones.
    Returns (list, notes, down) where notes are sentences for the page and down is True when GitHub could not be asked at all
    (the list stored by the last good run is then used). One extra repository that cannot be read does not affect the others (its last
    stored entry is kept and the note names it). A repository that disappears from the list stays in, marked `gone`, with its last
    known data, until it is put in `code_repos.exclude`."""
    cr = cfg["code_repos"]
    stored = _load_list(out)
    notes = []
    if refresh and gh_bin:
        try:
            lst = _gh_json(gh_bin, ["repo", "list", cr["owner"], "--source", "-L", "500", "--json", "name,isEmpty,isFork,defaultBranchRef"])
        except G.GhError as ex:
            lst = None
            notes.append("GitHub could not be asked for the repository list (%s); the list from the last good run and the stored clones and caches are used." % ex.category)
        if lst is not None:
            res = []
            for r in lst:
                full = "%s/%s" % (cr["owner"], r["name"])
                if r.get("isFork") or _excluded(full, cr):
                    continue
                res.append({"full": full, "branch": (r.get("defaultBranchRef") or {}).get("name") or "", "empty": bool(r.get("isEmpty"))})
            old = {x["full"]: x for x in (stored or [])}
            for full in cr.get("extra", []):
                if _excluded(full, cr):
                    continue
                try:
                    r = _gh_json(gh_bin, ["repo", "view", full, "--json", "name,isEmpty,isFork,defaultBranchRef"])
                    res.append({"full": full, "branch": (r.get("defaultBranchRef") or {}).get("name") or "", "empty": bool(r.get("isEmpty"))})
                except G.GhError as ex:
                    if full in old:
                        res.append(dict(old[full], gone=True))
                    notes.append("%s could not be read from GitHub (%s)%s." % (full.split("/")[1], ex.category,
                                 "; its last known data is used" if full in old else " and nothing is stored for it"))
            seen = {r["full"] for r in res}
            for full, o in old.items():
                if full not in seen and not _excluded(full, cr):
                    res.append(dict(o, gone=True))
                    if not any(n.startswith(full.split("/")[1] + " ") for n in notes):
                        notes.append("%s is no longer in the repository list; its last known data stays in the totals until it is added to code_repos.exclude." % full.split("/")[1])
            for r in res:
                name = r["full"].split("/")[1]
                r["group"] = group_of(name, cr)
                r["shared"] = r["full"] in cr.get("shared_repos", [])
            _atomic(os.path.join(out, "code", "repos.json"), res)
            return res, notes, False
    elif refresh:
        notes.append("The gh command was not found; the list from the last good run and the stored clones and caches are used.")
    if stored is None:
        raise G.GhError("no repository list available", "other")
    return [r for r in stored if not _excluded(r["full"], cr)], notes, bool(refresh)


def lines_row(a, m, g):
    return {"added_new": a, "modified": m, "gross_removed": g, "touched": a + m, "deleted": g - m}


def today():
    return dt.date.today().isoformat()


def process_repo(repo, cfg, out, labels, tz, refresh, git_bin, gh_bin, owner_login, gql, runner=None, down=False, memo=None):
    """One repository. Returns {"repo": meta, "git_status", "issues_status", "git_as_of", "issues_as_of", "weeks": {label: fields}}.
    `down` means GitHub could not be reached at all: stored clones and caches are used and marked stale."""
    full, branch = repo["full"], repo["branch"]
    res = {"repo": repo, "git_status": None, "issues_status": None, "git_as_of": None, "issues_as_of": None, "weeks": {}, "notes": []}
    gdir = R.clone_dir(out, full)
    gst = None
    st = None
    if repo.get("empty") or not branch:
        res["git_status"] = "empty"
        res["git_as_of"] = today()
    else:
        if memo is not None and full in memo:
            res["git_status"] = memo[full]
        elif down:
            res["git_status"] = "stale" if R.clone_usable(gdir) else "missing"
        elif refresh:
            res["git_status"] = R.refresh_clone(git_bin, gh_bin, full, branch, out, runner=runner)
        else:
            res["git_status"] = "cached" if R.clone_usable(gdir) else "missing"
        if memo is not None:
            memo[full] = res["git_status"]
        if repo.get("gone") and res["git_status"] == "fresh":
            res["git_status"] = "stale"  # no longer in the list: shown with its last known data
        if res["git_status"] != "missing":
            git = R.Git(git_bin, gdir)
            try:
                head = git.run(["rev-parse", "--verify", "refs/heads/" + branch]).decode().strip()
                st = R.load_state(out, full, cfg, tz)
                before = (st.get("head"), len(st.get("loc", {})), len(st.get("blobs", {})), st.get("fetched"))
                st, _ = R.update_history(git, st, head, cfg, tz)
                if res["git_status"] == "fresh":
                    st["fetched"] = today()
                gst = R.week_rows(git, st, labels, tz, cfg)
                if before != (st.get("head"), len(st["loc"]), len(st["blobs"]), st.get("fetched")):
                    _atomic(R.state_path(out, full), st)
                res["git_as_of"] = st.get("fetched")
            except (R.GitError, OSError, ValueError, KeyError, TypeError) as ex:
                res["git_status"] = "missing"
                res["notes"].append("history could not be read (%s)" % type(ex).__name__)
    for l in labels:
        w = {}
        if res["git_status"] == "empty":
            z = lines_row(0, 0, 0)
            w.update({"lines": {"owner": z, "all": dict(z)}, "loc_start": 0, "loc_end": 0, "residual": 0,
                      "loc_by_class": {"code": 0, "test": 0, "config": 0}})
        elif gst is not None:
            r = gst[l]
            w.update({"lines": {"owner": lines_row(*r["lines"]["owner"]), "all": lines_row(*r["lines"]["all"])},
                      "loc_start": r["loc_start"], "loc_end": r["loc_end"], "loc_by_class": r["loc_by_class"], "residual": r["residual"]})
        else:
            w.update({"lines": None, "loc_start": None, "loc_end": None, "loc_by_class": None, "residual": None})
        res["weeks"][l] = w
    # ---- issues
    cache = I.load_cache(out, full)
    have = cache.get("fetched") is not None
    if refresh and not down and not (memo is not None and ("i:" + full) in memo):
        try:
            new = I.fetch(full, owner_login, cache, gql)
            _atomic(I.cache_path(out, full), new)
            cache, res["issues_status"] = new, "fresh"
        except (G.GhError, KeyError, TypeError):
            res["issues_status"] = "stale" if have else "missing"
    elif memo is not None and ("i:" + full) in memo:
        res["issues_status"] = memo["i:" + full]
    elif down:
        res["issues_status"] = "stale" if have else "missing"
    else:
        res["issues_status"] = "cached" if have else "missing"
    if memo is not None:
        memo["i:" + full] = res["issues_status"]
    if repo.get("gone") and res["issues_status"] == "fresh":
        res["issues_status"] = "stale"
    if res["issues_status"] in OK_ISSUES:
        res["issues_as_of"] = cache.get("fetched")
        cnt = I.week_counts(cache, labels, tz)
        for l in labels:
            res["weeks"][l]["issues_created"] = cnt[l]["created"]
            res["weeks"][l]["issues_closed"] = cnt[l]["closed"]
    else:
        for l in labels:
            res["weeks"][l]["issues_created"] = None
            res["weeks"][l]["issues_closed"] = None
    return res


def build_rows(results, labels, stored=None):
    """label -> list of per-repository rows (the page and data shape).
    `stored` maps label -> a stored code block: when fresh data for a repository is missing, its stored figures are kept and
    marked stale with their date, never replaced by nothing."""
    out = {l: [] for l in labels}
    for r in results:
        repo = r["repo"]
        basis = "owner" if repo.get("shared") else "all"
        for l in labels:
            w = r["weeks"][l]
            row = {"repo": repo["full"], "group": repo["group"], "shared": bool(repo.get("shared")), "basis": basis,
                   "git_status": r["git_status"], "issues_status": r["issues_status"],
                   "git_as_of": r.get("git_as_of"), "issues_as_of": r.get("issues_as_of"), "gone": bool(repo.get("gone"))}
            row.update(w)
            old = None
            for sr in ((stored or {}).get(l) or {}).get("repos", []):
                if sr.get("repo") == repo["full"]:
                    old = sr
            if old is not None:
                if row["lines"] is None and old.get("lines") is not None:
                    for k in ("lines", "loc_start", "loc_end", "loc_by_class", "residual"):
                        row[k] = old.get(k)
                    row["git_status"] = "stale"
                    row["git_as_of"] = old.get("git_as_of") or (stored[l].get("as_of"))
                if row["issues_created"] is None and old.get("issues_created") is not None:
                    row["issues_created"], row["issues_closed"] = old["issues_created"], old.get("issues_closed")
                    row["issues_status"] = "stale"
                    row["issues_as_of"] = old.get("issues_as_of") or (stored[l].get("as_of"))
            out[l].append(row)
    return out


def counted(row, key):
    """The figure that counts for a row: owner series in shared repositories, all in the others. None when unavailable."""
    v = row.get(key)
    if v is None:
        return None
    return v[row["basis"]]


def totals(rows):
    """Sums over repository rows. When any repository has no usable data for a measure, that measure's total is None (not
    available): a total that leaves a repository out would read as a real, lower number. The per-repository rows stay."""
    t = {"issues_created": None, "issues_closed": None, "lines_touched": None, "lines_deleted": None,
         "loc_total": None, "loc_change": None, "loc_by_class": None, "repos": len(rows),
         "issues_unavailable": [], "lines_unavailable": [], "residual_repos": [], "stale_repos": [], "gone_repos": []}
    ic = ix = lt = ld = loc = ch = 0
    cls = {"code": 0, "test": 0, "config": 0}
    for r in rows:
        a, b = counted(r, "issues_created"), counted(r, "issues_closed")
        if a is None:
            t["issues_unavailable"].append(r["repo"])
        else:
            ic += a
            ix += b or 0
        if r.get("lines") is None:
            t["lines_unavailable"].append(r["repo"])
        else:
            ln = r["lines"][r["basis"]]
            lt += ln["touched"]
            ld += ln["deleted"]
            loc += r["loc_end"]
            ch += r["loc_end"] - r["loc_start"]
            for k in cls:
                cls[k] += (r.get("loc_by_class") or {}).get(k, 0)
            if r.get("residual"):
                t["residual_repos"].append(r["repo"])
        if r.get("gone"):
            t["gone_repos"].append(r["repo"])  # no longer listed: shown with its last known data, named by a note, not retried as a failure
        elif "stale" in (r.get("git_status"), r.get("issues_status")):
            t["stale_repos"].append(r["repo"])
    if rows and not t["issues_unavailable"]:
        t["issues_created"], t["issues_closed"] = ic, ix
    if rows and not t["lines_unavailable"]:
        t["lines_touched"], t["lines_deleted"], t["loc_total"], t["loc_change"] = lt, ld, loc, ch
        if all(r.get("loc_by_class") for r in rows):
            t["loc_by_class"] = cls
    t["partial"] = bool(t["issues_unavailable"] or t["lines_unavailable"])
    return t


def warnings_for(rows, tot, notes=()):
    w = list(notes)
    short = lambda names: ", ".join(n.split("/")[1] for n in names)
    if tot["lines_unavailable"]:
        w.append("Code lines are not available for: %s. The totals that need them (lines touched, deleted, total lines of code) are shown as not available, not as a lower number."
                 % short(tot["lines_unavailable"]))
    if tot["issues_unavailable"]:
        w.append("Issue counts are not available for: %s. The issue totals are shown as not available, not as a lower number." % short(tot["issues_unavailable"]))
    stale = []
    for r in rows:
        if not r.get("gone") and "stale" in (r.get("git_status"), r.get("issues_status")):
            d = r.get("git_as_of") if r.get("git_status") == "stale" else r.get("issues_as_of")
            stale.append("%s (stored copy from %s)" % (r["repo"].split("/")[1], d or "an earlier run"))
    if stale:
        w.append("Could not refresh from GitHub: %s. The stored copy was used, so recent work there may be missing." % ", ".join(stale))
    if tot["residual_repos"]:
        w.append("Built-in check failed for: %s. The change in total lines of code does not equal lines added minus lines removed there; see the repository table."
                 % short(tot["residual_repos"]))
    return w


def gather(cfg, out, labels, tz, refresh=True, progress=True, runner=None, gql=None, git_bin=None, gh_bin=None, stored=None, memo=None):
    """Returns ({label: block}, degraded). A block is {"repos": rows, "totals": {...}, "warnings": [...], "as_of": date}.
    `stored` maps label -> stored block (kept per repository when fresh data is missing). `memo` is a dict shared by several
    calls in one run so a repository is refreshed once. Returns ({}, True) when no repository list can be had at all.
    When GitHub cannot be reached, stored clones, caches and the last known repository list are used and marked stale."""
    labels = sorted(labels)
    down = False
    notes = []
    try:
        git_bin = git_bin or R.resolve_git(cfg)
    except R.GitError:
        print("code measures: not available (git missing)", file=sys.stderr)
        return {}, True
    if gh_bin is None:
        try:
            gh_bin = G.resolve_gh(cfg)
        except G.GhError:
            gh_bin = None
            if refresh:
                down = True
    try:
        repos, dnotes, ddown = discover(cfg, gh_bin, out, refresh)
        notes += dnotes
        down = down or ddown
    except G.GhError as ex:
        print("code measures: not available (%s)" % ex.category, file=sys.stderr)
        return {}, True
    owner_login = cfg["github"].get("login") or ""
    if refresh and not down:
        try:
            owner_login = G.login(cfg, gh_bin)
        except G.GhError as ex:
            down = True
            notes.append("GitHub sign-in could not be confirmed (%s); stored clones and caches were used." % ex.category)
    if down and not any("stored" in n for n in notes):
        notes.append("GitHub could not be reached; stored clones and caches were used.")
    if gql is None:
        gql = lambda q, v: G.gh_graphql(q, v, gh_bin=gh_bin, retries=cfg.get("gh_retries", 3), backoff=cfg.get("gh_backoff_s", [2, 6]))
    if progress:
        print("code measures: %d repositories" % len(repos), file=sys.stderr)
    workers = int(cfg["code_repos"].get("workers", 4))

    def one(repo):
        try:
            r = process_repo(repo, cfg, out, labels, tz, refresh, git_bin, gh_bin, owner_login, gql, runner, down, memo)
        except Exception as ex:  # one repository must never stop the others
            r = {"repo": repo, "git_status": "missing", "issues_status": "missing", "git_as_of": None, "issues_as_of": None,
                 "notes": [type(ex).__name__],
                 "weeks": {l: {"lines": None, "loc_start": None, "loc_end": None, "loc_by_class": None, "residual": None,
                               "issues_created": None, "issues_closed": None} for l in labels}}
        if progress:
            print("  %s: git %s, issues %s" % (repo["full"], r["git_status"], r["issues_status"]), file=sys.stderr)
        return r

    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        results = list(ex.map(one, repos))
    rows = build_rows(results, labels, stored)
    blocks = {}
    degraded = bool(notes)
    for l in labels:
        rs = sorted(rows[l], key=lambda r: r["repo"].lower())
        tot = totals(rs)
        blocks[l] = {"repos": rs, "totals": tot, "warnings": warnings_for(rs, tot, notes), "as_of": today()}
        if tot["partial"] or tot["stale_repos"]:
            degraded = True
    return blocks, degraded


def needs_repair(week):
    """True when a stored week has no code data, or its code data is partial or stale."""
    code = week.get("code")
    if not code:
        return True
    t = code.get("totals") or {}
    return bool(t.get("partial") or t.get("stale_repos") or t.get("issues_created") is None or t.get("loc_total") is None)
