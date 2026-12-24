"""Per-commit rows from the stored bare clones (read-only; no network). One file per repository under <out>/history/raw/commits/.

Per commit: sha, author epoch, committer epoch, owner (author name matches owner_author_regex), merge, first-parent, lines touched and
deleted (the weekly report's method, over code, test and config files) and added lines by file class from `git log --numstat` (per-file cap
applied, the same cap and classes as the weekly pull-request method). No names, e-mail addresses or messages are kept.

Two kinds of commit are read:
  * every non-merge commit reachable from the default branch head (the work events: counted as commits, used for active days and sessions);
  * every first-parent commit, merges included, diffed against its first parent (the lines, dated by committer date, as in the weekly method)."""
import json
import os
import re

import hist_common as H
import metrics as M
import repos as R

ALGO = "h3"
COUNTED = ("code", "test", "config", "docs")
# own: author name matches the owner pattern; kind: 0 other author, 1 configured AI app-builder bot, 2 other [bot] account.
# touched_l / deleted_l: the weekly method lines of a first-parent commit (landing date, committer time). touched / deleted: the weekly method hunk method for the
# commit itself against its parent (non-merge commits only; dated by author time). add_*: added lines by class from numstat of the commit itself.
FIELDS = ["sha", "at", "ct", "own", "kind", "merge", "fp", "touched_l", "deleted_l", "touched", "deleted", "add_code", "add_test", "add_config", "add_docs",
          "add_raw", "capped"]


def commits_dir(out):
    return os.path.join(out, "history", "raw", "commits")


def commits_path(out, full):
    return os.path.join(commits_dir(out), full.replace("/", "__") + ".json")


def cache_key(cfg, tz):
    import hashlib
    blob = json.dumps({"ck": R.class_key(cfg, tz), "cap": cfg["github"]["per_file_line_cap"], "a": ALGO}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def numstat_path(p):
    """The new path of a numstat entry: `a/{old => new}/b`, `old => new` or a plain path."""
    end = p.rfind("}")
    arrow = p.rfind(" => ", 0, max(end, 0))
    start = p.rfind("{", 0, max(arrow, 0))
    if start >= 0:
        return (p[:start] + p[arrow + 4:end] + p[end + 1:]).replace("//", "/")
    if " => " in p:
        return p.split(" => ", 1)[1]
    return p


BOT_LIKE = re.compile(r"(\[bot\]$|\bbot\b|\bagent\b)", re.I)


def author_kind(name, cfg):
    """0 other author, 1 a configured AI app-builder bot (history.bot_authors), 2 any other [bot] account."""
    low = (name or "").strip().lower()
    for grp in cfg["history"].get("bot_authors", []):
        if low in [n.lower() for n in grp["names"]]:
            return 1
    return 2 if low.endswith("[bot]") else 0


def parse_numstat(stream, cfg, own_re):
    """Yields one dict per commit from `git log --no-merges --numstat --format=%x01<sha>\\t<ct>\\t<at>\\t<parents>\\t<name>`: the commit itself
    against its parent, added lines by file class (per-file cap), and the author kind. The name is classified and then dropped."""
    cap = cfg["github"]["per_file_line_cap"]
    cur = None
    cache = {}

    def cls(path):
        c = cache.get(path)
        if c is None:
            c = cache[path] = M.classify_path(path, cfg)
        return c

    for raw in stream:
        line = raw.rstrip(b"\n").decode("utf-8", "replace")
        if line[:1] == "\x01":
            if cur is not None:
                yield cur
            f = line[1:].split("\t", 4)
            nm = f[4] if len(f) > 4 else ""
            cur = {"sha": f[0], "ct": R.commit_time(f[1]), "at": R.commit_time(f[2]), "merge": 1 if len(f[3].split()) > 1 else 0,
                   "own": 1 if own_re.search(nm) else 0, "kind": author_kind(nm, cfg), "botlike": nm if BOT_LIKE.search(nm) else None,
                   "add": {k: 0 for k in COUNTED}, "add_raw": 0, "capped": 0}
            continue
        if cur is None or not line:
            continue
        parts = line.split("\t", 2)
        if len(parts) < 3 or not parts[0].isdigit():
            continue  # binary files show "-"
        add = int(parts[0])
        k = cls(numstat_path(parts[2]))
        if k not in COUNTED:
            continue
        cur["add_raw"] += add
        use = min(add, cap)
        cur["capped"] += add - use
        cur["add"][k] += use
    if cur is not None:
        yield cur


def commit_log_args():
    return ["log", "--no-merges", "--full-history", "--root", "-M", "--patch-with-raw", "--full-index", "-U0", "--no-color", "--no-ext-diff", "--no-textconv",
            "--format=%x01%H%x09%ct%x09%an"]


def stale_rows(out, full):
    """The last good per-commit rows stored for a repository (when its clone cannot be read), or None."""
    old = H.load_json(commits_path(out, full))
    if isinstance(old, dict) and old.get("fields") == FIELDS and isinstance(old.get("rows"), list) and old["rows"]:
        return {"status": "stale", "rows": old["rows"], "botlike": old.get("botlike", {})}
    return None


def scan_repo(cfg, tz, out, repo, git_bin):
    """Read one repository. Returns {"status": "ok"|"missing"|"empty", ...}. Uses the stored cache when the head is unchanged.
    Rows: every non-merge commit reachable from the head (the commit against its parent: lines, added lines by class, author kind)
    plus the first-parent landing lines (touched_l, deleted_l) of every first-parent commit, merges included."""
    full, branch = repo["full"], repo["branch"]
    if repo.get("empty") or not branch:
        return {"status": "empty", "rows": [], "botlike": {}}
    gdir = R.clone_dir(out, full)
    if not R.clone_usable(gdir):
        return stale_rows(out, full) or {"status": "missing", "rows": [], "botlike": {}}
    git = R.Git(git_bin, gdir)
    try:
        head = git.run(["rev-parse", "--verify", "refs/heads/" + branch]).decode().strip()
    except R.GitError:
        return stale_rows(out, full) or {"status": "missing", "rows": [], "botlike": {}}
    key = cache_key(cfg, tz)
    old = H.load_json(commits_path(out, full))
    if isinstance(old, dict) and old.get("head") == head and old.get("key") == key and old.get("fields") == FIELDS:
        return {"status": "ok", "rows": old["rows"], "cached": True, "head": head, "botlike": old.get("botlike", {})}
    own_re = R.owner_regex(cfg)
    is_code = R.make_is_code(cfg)
    rows = {}
    botlike = {}
    # 1. each non-merge commit against its parent: numstat by class, then the the weekly method hunk lines
    proc = git.stream(["log", "--no-merges", "--root", "-M", "--numstat", "--no-color", "--no-ext-diff", "--no-textconv",
                       "--format=%x01%H%x09%ct%x09%at%x09%P%x09%an", head])
    try:
        for c in parse_numstat(proc.stdout, cfg, own_re):
            a = c["add"]
            rows[c["sha"]] = {"sha": c["sha"], "at": c["at"], "ct": c["ct"], "own": c["own"], "kind": c["kind"], "merge": 0, "fp": 0,
                              "touched_l": 0, "deleted_l": 0, "touched": 0, "deleted": 0, "add": a, "add_raw": c["add_raw"], "capped": c["capped"]}
            if c["botlike"]:
                botlike[c["botlike"]] = botlike.get(c["botlike"], 0) + 1
    finally:
        proc.stdout.close()
        rc = proc.wait()
        proc._timer.cancel()
    if rc != 0:
        raise R.GitError("git log failed")
    blobs = R.BlobCounter(git, {})
    try:
        proc = git.stream(commit_log_args() + [head, "--"] + R.prefilter_pathspecs(cfg))
        try:
            for sha, ct, author, an, mod, gr in R.parse_log(proc.stdout, is_code, blobs):
                if sha in rows:
                    rows[sha]["touched"] = an + mod
                    rows[sha]["deleted"] = gr - mod
        finally:
            proc.stdout.close()
            rc = proc.wait()
            proc._timer.cancel()
        if rc != 0:
            raise R.GitError("git log failed")
        # 2. the landing view: first-parent commits, merges included, against their first parent (the weekly method)
        fp_meta = {}
        proc = git.stream(["log", "--first-parent", "--format=%H%x09%ct%x09%at%x09%P%x09%an", head])
        try:
            for raw in proc.stdout:
                f = raw.decode("utf-8", "replace").rstrip("\n").split("\t", 4)
                if len(f) >= 4:
                    fp_meta[f[0]] = (R.commit_time(f[1]), R.commit_time(f[2]), 1 if len(f[3].split()) > 1 else 0, f[4] if len(f) > 4 else "")
        finally:
            proc.stdout.close()
            proc.wait()
            proc._timer.cancel()
        for sha, ct, author, an, mod, gr in R.scan(git, head, cfg, is_code, blobs):
            if sha in fp_meta:
                m = fp_meta[sha]
                r = rows.setdefault(sha, {"sha": sha, "at": m[1], "ct": m[0], "own": 1 if own_re.search(m[3]) else 0, "kind": author_kind(m[3], cfg),
                                          "merge": m[2], "fp": 1, "touched_l": 0, "deleted_l": 0, "touched": 0, "deleted": 0,
                                          "add": {k: 0 for k in COUNTED}, "add_raw": 0, "capped": 0})
                r["touched_l"] = an + mod
                r["deleted_l"] = gr - mod
        for sha, m in fp_meta.items():
            if sha not in rows:  # a merge commit with no code lines: still a first-parent commit
                rows[sha] = {"sha": sha, "at": m[1], "ct": m[0], "own": 1 if own_re.search(m[3]) else 0, "kind": author_kind(m[3], cfg), "merge": m[2],
                             "fp": 1, "touched_l": 0, "deleted_l": 0, "touched": 0, "deleted": 0, "add": {k: 0 for k in COUNTED}, "add_raw": 0, "capped": 0}
            rows[sha]["fp"] = 1
    finally:
        blobs.close()
    out_rows = []
    for sha in sorted(rows):
        r = rows[sha]
        a = r["add"]
        out_rows.append([sha, r["at"], r["ct"], r["own"], r["kind"], r["merge"], r["fp"], r["touched_l"], r["deleted_l"], r["touched"], r["deleted"],
                         a["code"], a["test"], a["config"], a["docs"], r["add_raw"], r["capped"]])
    H.atomic_json(commits_path(out, full), {"repo": full, "head": head, "key": key, "fields": FIELDS, "rows": out_rows, "botlike": botlike})
    return {"status": "ok", "rows": out_rows, "cached": False, "head": head, "botlike": botlike}


def row_dict(r):
    return dict(zip(FIELDS, r))


# ---------------------------------------------------------------- stock (total lines of code at month ends)
def stock_for_repo(cfg, tz, out, repo, git_bin, boundaries, final_epoch):
    """{month: [code, test, config]} at the end of each month (boundaries: list of (month, end_epoch)), plus the blob list at the end
    of the period for the duplicate-content check. Reuses and extends the weekly report's cached state for the repository."""
    full, branch = repo["full"], repo["branch"]
    gdir = R.clone_dir(out, full)
    if repo.get("empty") or not branch:
        return {"status": "empty", "stock": {m: [0, 0, 0] for m, _ in boundaries}, "blobs": []}
    if not R.clone_usable(gdir):
        return {"status": "missing", "stock": None, "blobs": []}
    git = R.Git(git_bin, gdir)
    try:
        head = git.run(["rev-parse", "--verify", "refs/heads/" + branch]).decode().strip()
        st = R.load_state(out, full, cfg, tz)
        before = (st.get("head"), len(st.get("loc", {})), len(st.get("blobs", {})))
        st, _ = R.update_history(git, st, head, cfg, tz)
        class_of = R.make_class_of(cfg)
        stock = {}
        for mo, end in boundaries:
            stock[mo] = list(R.loc_at(git, st, R.boundary_commit(st, end), class_of))
        blobs = []
        c = R.boundary_commit(st, final_epoch)
        if c:
            blobs = tree_blobs(git, st, c, class_of)
        if before != (st.get("head"), len(st["loc"]), len(st["blobs"])):
            import code_metrics as CM
            CM._atomic(R.state_path(out, full), st)
        return {"status": "ok", "stock": stock, "blobs": blobs}
    except (R.GitError, OSError, ValueError, KeyError, TypeError):
        return {"status": "missing", "stock": None, "blobs": []}


def tree_blobs(git, state, commit, class_of):
    """[(blob sha, class, non-blank lines)] for the code files of a tree."""
    out = git.run(["ls-tree", "-r", "-z", "--full-tree", commit], timeout=900)
    bc = R.BlobCounter(git, state["blobs"])
    res = []
    try:
        for ent in out.split(b"\0"):
            if not ent:
                continue
            meta, _, path = ent.partition(b"\t")
            mode, typ, sha = meta.decode().split()
            if typ != "blob" or mode == "120000":
                continue
            c = class_of(path.decode("utf-8", "replace"))
            if c:
                res.append((sha, c, bc.count(sha)))
    finally:
        bc.close()
    return res
