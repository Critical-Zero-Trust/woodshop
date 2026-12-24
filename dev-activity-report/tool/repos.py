"""Code-line measures from git history. Read-only: clone and fetch only, never push, never write to GitHub.

Lines come from the default branch, first-parent history, each commit diffed against its first parent with rename
detection and zero context. A "line" is a non-blank physical line; a "code file" is one the existing file classes call
code, test or config. See docs/methodology.html for the exact definitions."""
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading

import metrics as M
import weeks as W

ALGO_VERSION = 2
CODE_CLASSES = ("code", "test", "config")
SAFE_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
GIT_CANDIDATES = ["/usr/bin/git", "/opt/homebrew/bin/git", "/usr/local/bin/git"]


class GitError(Exception):
    pass


def resolve_git(cfg=None):
    for c in (cfg or {}).get("git_path", GIT_CANDIDATES):
        if os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    w = shutil.which("git")
    if w:
        return w
    raise GitError("git not found")


def git_env():
    env = {"PATH": SAFE_PATH, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C", "GIT_CONFIG_NOSYSTEM": "0"}
    for k in ("HOME", "USER", "LOGNAME", "TMPDIR"):
        if os.environ.get(k):
            env[k] = os.environ[k]
    return env


class Git:
    """One bare repository. All calls go through here so the environment is always the same."""

    def __init__(self, git_bin, gitdir):
        self.bin = git_bin
        self.dir = gitdir

    def cmd(self, args):
        return [self.bin, "-c", "core.quotepath=false", "-c", "diff.renameLimit=20000", "--git-dir=" + self.dir] + list(args)

    def run(self, args, timeout=600):
        p = subprocess.run(self.cmd(args), capture_output=True, env=git_env(), timeout=timeout)
        if p.returncode != 0:
            raise GitError("git %s failed: %s" % (args[0], p.stderr.decode("utf-8", "replace")[-200:]))
        return p.stdout

    def stream(self, args, limit_s=3600):
        """A streaming git call that is killed after limit_s seconds (the reader then sees the end of output and the exit code)."""
        p = subprocess.Popen(self.cmd(args), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=git_env())
        t = threading.Timer(limit_s, p.kill)
        t.daemon = True
        t.start()
        p._timer = t
        return p


# ---------------------------------------------------------------- classification
def class_key(cfg, tz):
    """Cache key: the classification config, the time zone and the algorithm version."""
    """Everything that changes what a cached history means: the classification, the time zone, which author names are the
    owner's, and the algorithm version."""
    blob = json.dumps({"fc": cfg["file_classes"], "tz": str(tz), "v": ALGO_VERSION,
                       "owner_regex": cfg.get("code_repos", {}).get("owner_author_regex")}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def make_class_of(cfg):
    """path -> "code", "test", "config" or None (not a code file)."""
    cache = {}

    def class_of(path):
        if path not in cache:
            c = M.classify_path(path, cfg)
            cache[path] = c if c in CODE_CLASSES else None
        return cache[path]
    return class_of


def make_is_code(cfg):
    class_of = make_class_of(cfg)
    return lambda path: class_of(path) is not None


def prefilter_pathspecs(cfg):
    """Pathspecs that leave out files the classifier calls excluded or docs, so git never prints their diffs.
    This is only a speed-up: every path that survives is classified again. A path left out here is one the
    classifier would not count, so the result is the same (a rename across the boundary is a whole-file add or
    delete either way)."""
    fc = cfg["file_classes"]
    specs = []
    for b in fc["excluded_basenames"]:
        specs.append(":(exclude,glob)**/" + b)
    for s in fc["excluded_suffixes"]:
        if s == ".html" and fc.get("code_html_allow"):
            continue
        specs.append(":(exclude)*" + s)
    for s in fc["docs_suffixes"]:
        specs.append(":(exclude,icase)*" + s)
    for d in fc["excluded_dirs"]:
        specs.append(":(exclude,glob)**/%s/**" % d)
    for s in fc.get("excluded_dir_suffixes", []):
        specs.append(":(exclude,glob)**/*%s/**" % s)
    for s in fc["excluded_substrings"]:
        specs.append(":(exclude,icase)*" + s + "*")
    return specs


# ---------------------------------------------------------------- blobs
def nonblank_lines(data):
    """Non-blank physical lines of a blob; a blob with a NUL byte in its first 8000 bytes is binary (git's rule) and has none."""
    if b"\0" in data[:8000]:
        return 0
    return sum(1 for ln in data.split(b"\n") if ln.strip())


class BlobCounter:
    """Non-blank line counts by blob sha, through one `git cat-file --batch` process. Counts are cached by sha."""

    def __init__(self, git, cache, limit_s=1800):
        self.git = git
        self.cache = cache
        self.proc = None
        self.limit = limit_s
        self.timer = None

    def _start(self):
        if self.proc is None:
            self.proc = subprocess.Popen(self.git.cmd(["cat-file", "--batch"]), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, env=git_env())
            self.timer = threading.Timer(self.limit, self.proc.kill)  # a hung git is killed, the read then fails
            self.timer.daemon = True
            self.timer.start()

    def count(self, sha):
        v = self.cache.get(sha)
        if v is not None:
            return v
        self._start()
        self.proc.stdin.write(sha.encode() + b"\n")
        self.proc.stdin.flush()
        head = self.proc.stdout.readline().split()
        if len(head) < 3 or head[1] != b"blob":
            raise GitError("object %s not readable" % sha[:8])
        size = int(head[2])
        data = self.proc.stdout.read(size)
        self.proc.stdout.read(1)
        v = nonblank_lines(data)
        self.cache[sha] = v
        return v

    def close(self):
        if self.timer is not None:
            self.timer.cancel()
            self.timer = None
        if self.proc is not None:
            try:
                self.proc.stdin.close()
                self.proc.wait(timeout=30)
            except Exception:
                self.proc.kill()
            self.proc = None


# ---------------------------------------------------------------- history
def _unquote(p):
    p = p.rstrip(b"\r")
    if len(p) >= 2 and p[:1] == b'"' and p[-1:] == b'"':
        try:
            return p[1:-1].decode("unicode_escape").encode("latin-1").decode("utf-8", "replace")
        except (UnicodeDecodeError, UnicodeEncodeError):
            return p[1:-1].decode("utf-8", "replace")
    return p.decode("utf-8", "replace")


def _hunk_lines(add, rem):
    mod = min(add, rem)
    return add - mod, mod, rem


def parse_log(stream, is_code, blobs):
    """Parse `git log --patch-with-raw -U0` output. Yields (sha, committer_ts, author, added_new, modified, gross_removed)
    per commit, over code files only.

    Per hunk, a = non-blank added lines, r = non-blank removed lines: modified = min(a, r), added_new = a - modified,
    gross_removed = r. A rename between code and not-code is a whole-file add or delete."""
    cur = None
    entries = []
    blk = -1
    in_hunk = False
    ha = hr = 0
    acc = None  # [added_new, modified, gross_removed] for the current block, or None when the block is not counted
    totals = [0, 0, 0]

    def close_hunk():
        nonlocal ha, hr, in_hunk
        if in_hunk and acc is not None:
            n, m, g = _hunk_lines(ha, hr)
            acc[0] += n
            acc[1] += m
            acc[2] += g
        ha = hr = 0
        in_hunk = False

    def close_block():
        nonlocal acc
        close_hunk()
        if acc is not None:
            for i in range(3):
                totals[i] += acc[i]
        acc = None

    def finish():
        nonlocal cur, totals
        close_block()
        if cur is not None:
            # whole-file cases for renames across the code boundary come from the raw entries
            for ent in entries:
                if ent["whole"] is not None:
                    kind, sha = ent["whole"]
                    n = blobs.count(sha)
                    if kind == "add":
                        totals[0] += n
                    else:
                        totals[2] += n
            yield (cur[0], cur[1], cur[2], totals[0], totals[1], totals[2])
        cur = None

    for raw in stream:
        line = raw.rstrip(b"\n")
        if line[:1] == b"\x01":
            for r in finish():
                yield r
            parts = line[1:].decode("utf-8", "replace").split("\t", 2)
            cur = (parts[0], commit_time(parts[1]), parts[2] if len(parts) > 2 else "")
            entries = []
            totals = [0, 0, 0]
            blk = -1
            in_hunk = False
            acc = None
            continue
        if cur is None:
            continue
        if line.startswith(b"diff --git "):
            close_block()
            blk += 1
            ent = entries[blk] if blk < len(entries) else None
            acc = [0, 0, 0] if (ent is not None and ent["count_hunks"]) else None
            continue
        if line[:1] == b":" and blk == -1:
            f = line.split(b"\t")
            meta = f[0].split()
            if len(meta) < 5:
                continue
            mo, mn, so, sn, st = meta[0][1:], meta[1], meta[2].decode(), meta[3].decode(), meta[4][:1]
            ent = {"count_hunks": False, "whole": None}
            entries.append(ent)
            if st == b"T":
                # a file replaced by a symlink (or back): git prints two diff blocks for this one entry, a deletion then an
                # addition. Only the side that is a regular file counts.
                path = _unquote(f[1]) if len(f) >= 2 else ""
                reg = (b"100644", b"100755")
                ent["count_hunks"] = mo in reg and is_code(path)
                second = {"count_hunks": mn in reg and is_code(path), "whole": None}
                entries.append(second)
                continue
            if mo in (b"120000", b"160000") or mn in (b"120000", b"160000"):
                continue
            if st in (b"R", b"C") and len(f) >= 3:
                old, new = _unquote(f[1]), _unquote(f[2])
                co, cn = is_code(old), is_code(new)
                if co and cn:
                    ent["count_hunks"] = True
                elif co and not cn:
                    ent["whole"] = ("del", so)
                elif cn and not co:
                    ent["whole"] = ("add", sn)
            elif len(f) >= 2:
                if is_code(_unquote(f[1])):
                    ent["count_hunks"] = True
            continue
        if blk >= 0:
            if line[:2] == b"@@":
                close_hunk()
                in_hunk = True
                continue
            if in_hunk and acc is not None:
                c = line[:1]
                if c == b"+":
                    if line[1:].strip():
                        ha += 1
                elif c == b"-":
                    if line[1:].strip():
                        hr += 1
    for r in finish():
        yield r


def log_args():
    return ["log", "--first-parent", "-m", "--root", "-M", "--patch-with-raw", "--full-index", "-U0", "--no-color",
            "--no-ext-diff", "--no-textconv", "--format=%x01%H%x09%ct%x09%an"]


def scan(git, rev, cfg, is_code, blobs):
    """Per-commit rows for the commits in `rev` (a revision or range), first-parent only."""
    args = log_args() + [rev, "--"] + prefilter_pathspecs(cfg)
    proc = git.stream(args)
    try:
        rows = list(parse_log(proc.stdout, is_code, blobs))
    finally:
        proc.stdout.close()
        rc = proc.wait()
        proc._timer.cancel()
    if rc != 0:
        raise GitError("git log failed")
    return rows


def commit_time(s):
    """A commit time as a number. Git accepts any number, so an absurd one is moved to 1970 or 2100: outside every report, and it breaks nothing."""
    return min(max(int(s), 0), 4102444800)


def chain_of(git, head):
    out = git.run(["log", "--first-parent", "--reverse", "--format=%H %ct", head]).decode()
    res = []
    for ln in out.splitlines():
        a, b = ln.split()
        res.append([a, commit_time(b)])
    return res


def new_state(cfg, tz):
    return {"key": class_key(cfg, tz), "head": None, "chain": [], "days": {}, "loc": {}, "blobs": {}}


def owner_regex(cfg):
    return re.compile(cfg["code_repos"]["owner_author_regex"], re.I)


def add_rows(state, rows, tz, own_re):
    for sha, ts, author, an, mod, gr in rows:
        day = dt.datetime.fromtimestamp(ts, tz).date().isoformat()
        d = state["days"].setdefault(day, {"o": [0, 0, 0], "a": [0, 0, 0]})
        series = ["a"] + (["o"] if own_re.search(author or "") else [])
        for s in series:
            d[s][0] += an
            d[s][1] += mod
            d[s][2] += gr


def update_history(git, state, head, cfg, tz):
    """Bring the cached state to `head`: only new first-parent commits are diffed when the old head is still on the chain."""
    is_code = make_is_code(cfg)
    own_re = owner_regex(cfg)
    if state.get("key") != class_key(cfg, tz):
        state = new_state(cfg, tz)
    if state["head"] == head:
        return state, False
    chain = chain_of(git, head)
    shas = [c[0] for c in chain]
    blobs = BlobCounter(git, state["blobs"])
    try:
        if state["head"] and state["head"] in set(shas):
            rows = scan(git, "%s..%s" % (state["head"], head), cfg, is_code, blobs)
        else:
            state = new_state(cfg, tz)
            rows = scan(git, head, cfg, is_code, blobs)
        add_rows(state, rows, tz, own_re)
    finally:
        blobs.close()
    state["head"] = head
    state["chain"] = chain
    return state, True


def boundary_commit(state, epoch):
    """The last first-parent commit (newest in chain order) committed before `epoch`; None before the repo existed."""
    for sha, ts in reversed(state["chain"]):
        if ts < epoch:
            return sha
    return None


def loc_at(git, state, commit, class_of):
    """Non-blank lines in all code files of the tree at `commit`, as [code, test, config] (zeros before the repo existed)."""
    if commit is None:
        return [0, 0, 0]
    v = state["loc"].get(commit)
    if v is not None:
        return v
    out = git.run(["ls-tree", "-r", "-z", "--full-tree", commit], timeout=900)
    blobs = BlobCounter(git, state["blobs"])
    tot = {"code": 0, "test": 0, "config": 0}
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
                tot[c] += blobs.count(sha)
    finally:
        blobs.close()
    v = [tot["code"], tot["test"], tot["config"]]
    state["loc"][commit] = v
    return v


def week_rows(git, state, labels, tz, cfg):
    """label -> {lines: {owner, all} each [added_new, modified, gross_removed], loc_start, loc_end, loc_by_class (end of week),
    residual}."""
    class_of = make_class_of(cfg)
    res = {}
    for label in labels:
        a, b = W.week_bounds(label, tz)
        days = [d[0] for d in W.day_ranges(label, tz)]
        lines = {"owner": [0, 0, 0], "all": [0, 0, 0]}
        for d in days:
            r = state["days"].get(d)
            if r:
                for i in range(3):
                    lines["owner"][i] += r["o"][i]
                    lines["all"][i] += r["a"][i]
        ls = sum(loc_at(git, state, boundary_commit(state, a), class_of))
        le_c = loc_at(git, state, boundary_commit(state, b), class_of)
        le = sum(le_c)
        an, mod, gr = lines["all"]
        res[label] = {"lines": lines, "loc_start": ls, "loc_end": le,
                      "loc_by_class": {"code": le_c[0], "test": le_c[1], "config": le_c[2]},
                      "residual": (le - ls) - ((an + mod) - gr)}
    return res


# ---------------------------------------------------------------- clones
def clone_dir(out, full):
    return os.path.join(out, "repos", full.replace("/", "__") + ".git")


def state_path(out, full):
    return os.path.join(out, "code", full.replace("/", "__") + ".json")


def load_state(out, full, cfg, tz):
    try:
        with open(state_path(out, full)) as f:
            st = json.load(f)
        if isinstance(st, dict) and st.get("key") == class_key(cfg, tz) and isinstance(st.get("days"), dict):
            return st
    except (OSError, ValueError):
        pass
    return new_state(cfg, tz)


def credential_args(gh_bin):
    return ["-c", "credential.helper=", "-c", "credential.helper=!%s auth git-credential" % gh_bin]


def clear_git_locks(d):
    """Remove lock files left in one of our own clones by a killed git. Only called while the run lock is held."""
    n = 0
    for dp, dn, fn in os.walk(d):
        for f in fn:
            if f.endswith(".lock"):
                try:
                    os.remove(os.path.join(dp, f))
                    n += 1
                except OSError:
                    pass
    return n


def clone_usable(d):
    return os.path.isdir(d) and os.path.isdir(os.path.join(d, "refs")) and os.path.isfile(os.path.join(d, "HEAD"))


def refresh_clone(git_bin, gh_bin, full, branch, out, runner=None):
    """Clone or fetch. Returns "fresh", "stale" (fetch failed, an older clone is used) or "missing" (no clone at all).
    The token is never stored: the credential helper is passed on the command line only. A first clone goes to a temporary
    folder and is renamed when it is complete, so an interrupted clone is never mistaken for one, and only a folder this
    call created is ever deleted. A damaged clone folder (no refs) is removed and cloned again."""
    run = runner or (lambda cmd, timeout: subprocess.run(cmd, capture_output=True, env=git_env(), timeout=timeout))
    d = clone_dir(out, full)
    url = "https://github.com/%s.git" % full
    if os.path.isdir(d) and not clone_usable(d):
        shutil.rmtree(d, ignore_errors=True)
    exists = os.path.isdir(d)
    tmp = None
    try:
        if exists:
            clear_git_locks(d)
            cmd = [git_bin] + credential_args(gh_bin) + ["--git-dir=" + d, "fetch", "--prune", "--force", url,
                                                           "+refs/heads/%s:refs/heads/%s" % (branch, branch)]
            p = run(cmd, 900)
        else:
            os.makedirs(os.path.dirname(d), exist_ok=True)
            tmp = "%s.tmp-%d" % (d, os.getpid())
            shutil.rmtree(tmp, ignore_errors=True)
            cmd = [git_bin] + credential_args(gh_bin) + ["clone", "--bare", "--single-branch", "--branch", branch, url, tmp]
            p = run(cmd, 3600)
            if p.returncode == 0 and os.path.isdir(tmp):
                os.rename(tmp, d)
                tmp = None
        if p.returncode == 0:
            return "fresh"
    except (subprocess.TimeoutExpired, OSError):
        pass
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
    return "stale" if exists else "missing"
