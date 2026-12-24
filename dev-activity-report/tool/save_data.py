"""Keep the data that cannot be rebuilt in git: copy it from the output folder into data/ and, on request, open the pull request.

Only the files named in SAVE are ever copied. The bare clones (repos/) and the copied chat files (history/private/, which hold prompts)
are not in that list, and a path that reaches either of them, or any symbolic link, is refused.
Nothing in data/ is ever deleted here, and a stored file is never replaced by an unreadable or much smaller one."""
import datetime as dt
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

SAVE = ("weeks/*.json", "reports/*.html", "usage-data.json", "config.json", "github/*.json", "issues/*.json", "code/*.json",
        "history/history-data.json", "history/copilot-chat/*.json", "history/raw/billing/*.json", "history/raw/commits/*.json",
        "history/raw/github/*.json")
NEVER = ("repos", "private")
DATA_DIR = "usage-report-data"  # default of `save_data.folder` in the settings
BRANCH_PREFIX = "usage-report-data-"
SHRINK_LIMIT = 0.5
SECRETS = [("GitHub token", re.compile(r"(?<![A-Za-z0-9])(?:gh[pousr]_[A-Za-z0-9]{20}|github_pat_[A-Za-z0-9_]{20})")),
           ("API key", re.compile(r"(?<![A-Za-z0-9])(?:sk-[A-Za-z0-9_-]{20}|A(?:KIA|SIA)[0-9A-Z]{16}|AIza[A-Za-z0-9_-]{35}|glpat-[A-Za-z0-9_-]{20}|xox[abprs]-[A-Za-z0-9-]{10})")),
           ("password", re.compile(r"(?i)\b(?:password|passwd|secret|bearer)\s*[=:]\s*[^\s\"',}]{8}|\bbearer [A-Za-z0-9._~+/-]{20}")),
           ("private key", re.compile(r"BEGIN [A-Z ]*PRIVATE KEY")),
           ("signed token", re.compile(r"(?<![A-Za-z0-9])eyJ[A-Za-z0-9_-]{20,}\."))]


class SaveError(Exception):
    pass


def select(out):
    """Relative paths to save, sorted. Raises SaveError on a symbolic link or on a folder that must never be saved."""
    rels = set()
    for pat in SAVE:
        for p in glob.glob(os.path.join(out, *pat.split("/"))):
            rel = os.path.relpath(p, out)
            parts = rel.split(os.sep)
            if any(x in NEVER for x in parts):
                raise SaveError("%s must never be saved" % rel)
            if any(os.path.islink(os.path.join(out, *parts[:i + 1])) for i in range(len(parts))):
                raise SaveError("%s is a symbolic link" % rel)
            if os.path.isfile(p) and not rel.endswith(".rejected.json"):
                rels.add(rel)
    return sorted(rels)


def copy(out, dest, patterns, write):
    """Copy the selected files into dest. Every file is read and scanned before the first one is written.
    Returns (written, unchanged, warnings). Raises SaveError when there is nothing to save or a scan matches."""
    rels = select(out)
    if not any(r.startswith("weeks" + os.sep) for r in rels):
        raise SaveError("no stored weeks in the output folder")
    hits, todo, warnings, unchanged = [], [], [], 0
    for rel in rels:
        try:
            with open(os.path.join(out, rel), encoding="utf-8") as f:
                text = f.read()
            if rel.endswith(".json"):
                json.loads(text)
        except (OSError, ValueError) as ex:
            warnings.append("%s could not be read (%s); the saved copy was kept" % (rel, type(ex).__name__))
            continue
        found = [n for n, rx in list(patterns) + SECRETS if rx.search(text)]
        if found:
            hits.append("%s (%s)" % (rel, ", ".join(found)))
            continue
        target = os.path.join(dest, rel)
        if os.path.exists(target):
            with open(target, encoding="utf-8", errors="replace") as f:
                old = f.read()
            if old == text:
                unchanged += 1
                continue
            if len(text) < SHRINK_LIMIT * len(old):
                warnings.append("%s is less than half the size of the saved copy; the saved copy was kept" % rel)
                continue
        todo.append((target, text, rel))
    if hits:
        raise SaveError("private content found, nothing was saved: " + "; ".join(hits))
    for target, text, _ in todo:
        write(target, text)
    return [t[2] for t in todo], unchanged, warnings


def _run(cmd, cwd=None):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=300)
    if p.returncode:
        raise SaveError("%s failed: %s" % (" ".join(cmd[:3]), (p.stderr or p.stdout).strip()[-300:]))
    return p.stdout.strip()


def save_by_pull_request(out, checkout, patterns, write, run=_run, now=None, folder=DATA_DIR, auto_merge=False):
    """Save through a temporary worktree of origin/main, so no existing checkout or branch is touched.
    Returns (pull request address or None when nothing changed, written, warnings)."""
    now = now or dt.datetime.now(dt.timezone.utc)
    # The saved files name private repositories and pull requests, so they only ever go to a private repository. Asked before anything is pushed.
    remote = run(["git", "-C", checkout, "remote", "get-url", "--push", "--all", "origin"])
    if len(remote.split("\n")) != 1:
        raise SaveError("the checkout pushes to more than one address; nothing was pushed")
    seen = run(["gh", "repo", "view", remote, "--json", "visibility", "-q", ".visibility"])
    if seen.strip().upper() != "PRIVATE":
        raise SaveError("the repository of this checkout is not private (%s); nothing was pushed" % (seen.strip() or "unknown"))
    run(["git", "-C", checkout, "fetch", "-q", "origin", "main"])
    branch = BRANCH_PREFIX + now.strftime("%Y%m%d-%H%M%S")
    with tempfile.TemporaryDirectory(prefix="usage-report-data-") as tmp:
        wt = os.path.join(tmp, "wt")
        run(["git", "-C", checkout, "worktree", "add", "-q", "--no-track", "-b", branch, wt, "origin/main"])
        try:
            written, _, warnings = copy(out, os.path.join(wt, *folder.split("/")), patterns, write)
            if not written:
                return None, written, warnings
            weeks = sorted(os.path.basename(r)[:-5] for r in select(out) if r.startswith("weeks" + os.sep))
            title = "data(usage-report): saved data through %s" % weeks[-1]
            run(["git", "add", "--", folder], wt)
            run(["git", "commit", "-q", "-m", title + "\n\nWritten by usage_report.py save-data."], wt)
            run(["git", "push", "-q", "origin", "HEAD:refs/heads/" + branch], wt)
            body = ("Generated data only: %d file(s) under `%s/`, copied by `usage_report.py save-data` after its privacy scan found "
                    "nothing. No code changes." % (len(written), folder))
            url = run(["gh", "pr", "create", "--base", "main", "--head", branch, "--title", title, "--body", body], wt).splitlines()[-1]
            try:
                if auto_merge:
                    run(["gh", "pr", "merge", url, "--auto", "--squash"], wt)
            except SaveError as ex:
                warnings.append("the pull request is open but automatic merging could not be switched on (%s)" % ex)
            return url, written, warnings
        finally:
            for cmd in (["worktree", "remove", "--force", wt], ["branch", "-q", "-D", branch]):
                try:
                    run(["git", "-C", checkout] + cmd)
                except SaveError as ex:
                    print("clean-up: %s" % ex, file=sys.stderr)
