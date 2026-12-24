"""Import VS Code Copilot chat history (read-only toward the source folder).

Reads workspaceStorage/*/chatSessions/*.json|jsonl, globalStorage/emptyWindowChatSessions/* and the older `interactive.sessions` key in
state.vscdb (read through a temporary private copy that is deleted again, because it can hold secrets).
A .jsonl file is a first snapshot line (kind 0) followed by patch lines (kind 1 set, kind 2 push, kind 3 delete) that are applied in order.

Two outputs, both under <out>/history/:
  private/vscode/<label>/   the chat files that were used (prompts inside: folders 0700, files 0600, never published, exported or uploaded)
  copilot-chat/<label>.json per request only: hashed id, time, model, prompt length in characters, elapsed milliseconds when recorded.
No prompt text, no path and no workspace name is written to copilot-chat/."""
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile

import hist_common as H

CHAT_DIRS = ("chatSessions", "emptyWindowChatSessions")
MAX_DEPTH = 7


class ImportError_(Exception):
    pass


VSCDB_NAMES = ("state.vscdb", "state.vscdb.backup")


def find_sources(root, errors=None):
    """(chat_files, vscdb_files) under root, as sorted relative paths. Symbolic links are not followed. A folder that cannot be listed is
    counted in errors["folders"] (os.walk would hide it)."""
    chats, dbs = [], []
    base_depth = root.rstrip(os.sep).count(os.sep)

    def onerr(e):
        if errors is not None:
            errors["folders"] = errors.get("folders", 0) + 1
    for dp, dn, fn in os.walk(root, followlinks=False, onerror=onerr):
        if dp.count(os.sep) - base_depth >= MAX_DEPTH:
            dn[:] = []
        dn.sort()
        parent = os.path.basename(dp)
        for f in sorted(fn):
            p = os.path.join(dp, f)
            if os.path.islink(p):
                continue
            if parent in CHAT_DIRS and f.endswith((".json", ".jsonl")):
                chats.append(os.path.relpath(p, root))
            elif f in VSCDB_NAMES:
                dbs.append(os.path.relpath(p, root))
    return chats, dbs


# ---------------------------------------------------------------- patch files
def _walk(obj, path):
    for k in path:
        obj = obj[k]
    return obj


def apply_patches(lines):
    """Rebuild the session object from a jsonl file. Returns (session or None, bad_lines). A line that cannot be read or applied is
    skipped and counted; the rest is still applied."""
    state = None
    bad = 0
    for raw in lines:
        raw = raw.strip()
        if not raw:
            continue
        try:
            o = json.loads(raw)
            kind = o.get("kind")
            if kind == 0:
                state = o["v"]
                continue
            if state is None:
                bad += 1
                continue
            path = o.get("k") or []
            if kind == 1:
                if not path:
                    state = o["v"]
                else:
                    _walk(state, path[:-1])[path[-1]] = o["v"]
            elif kind == 2:
                target = _walk(state, path)
                if "i" in o and isinstance(o["i"], int):
                    del target[o["i"]:]
                target.extend(o.get("v") or [])
            elif kind == 3:
                parent = _walk(state, path[:-1])
                if isinstance(parent, list):
                    del parent[path[-1]]
                else:
                    parent.pop(path[-1], None)
            else:
                bad += 1
        except (ValueError, RecursionError, KeyError, IndexError, TypeError, AttributeError):
            bad += 1
    return state, bad


def read_session_file(path):
    """Session objects in one chat file: [(session, bad_lines)]. A .json file holds one session (or a list of them)."""
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()
    if path.endswith(".jsonl"):
        s, bad = apply_patches(text.splitlines())
        return [(s, bad)] if isinstance(s, dict) else [(None, bad)]
    try:
        d = json.loads(text)
    except (ValueError, RecursionError):
        return [(None, 1)]
    if isinstance(d, dict) and isinstance(d.get("v"), dict) and "requests" in d["v"] and "requests" not in d:
        d = d["v"]
    if isinstance(d, list):
        return [(x, 0) for x in d if isinstance(x, dict)]
    return [(d, 0)] if isinstance(d, dict) else [(None, 1)]


# ---------------------------------------------------------------- requests
def _int(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def request_row(sess_id, req, fallback_ts=None, index=0):
    """One row from one request object, or None when it has no time at all. No text is kept: only its length.
    A request with no time of its own takes the fallback time (the session's creation or last-message time) and is flagged approx.
    elapsed_ms is the file's own elapsedMs; total_elapsed_ms is result.timings.totalElapsed. Which of the two is the running time is not
    established (see the history definitions), so neither is used as running time. system is true for requests VS Code started itself."""
    if not isinstance(req, dict):
        return None
    ts = _int(req.get("timestamp"))
    approx = False
    if ts is None:
        ts = _int(fallback_ts)
        approx = ts is not None
    if ts is None:
        return None
    rid = req.get("requestId") or req.get("providerRequestId") or req.get("id") or ("t%d" % ts if not approx else "i%d" % index)
    msg = req.get("message")
    text = msg.get("text") if isinstance(msg, dict) else (msg if isinstance(msg, str) else None)
    res = req.get("result")
    tim = res.get("timings") if isinstance(res, dict) else None
    hid = hashlib.sha256(("%s\0%s" % (sess_id, rid)).encode()).hexdigest()[:16]
    model = req.get("modelId") if isinstance(req.get("modelId"), str) else None
    return {"id": hid, "ts_ms": ts, "model": model, "prompt_chars": len(text) if isinstance(text, str) else None,
            "elapsed_ms": _int(req.get("elapsedMs")), "total_elapsed_ms": _int(tim.get("totalElapsed")) if isinstance(tim, dict) else None,
            "system": bool(req.get("isSystemInitiated")), "approx": approx}


def session_rows(sess, fallback_id):
    if not isinstance(sess, dict):
        return [], 0
    sid = sess.get("sessionId") or fallback_id
    reqs = sess.get("requests") or []
    rows, skipped = [], 0
    for i, r in enumerate(reqs):
        fb = _int(sess.get("creationDate")) if i == 0 else (_int(sess.get("lastMessageDate")) or _int(sess.get("creationDate")))
        row = request_row(sid, r, fb, i)
        if row is None:
            skipped += 1
        else:
            rows.append(row)
    return rows, skipped


def read_vscdb(path):
    """The older `interactive.sessions` value from a state.vscdb file: (list of sessions, raw json text). The database and its -wal file are
    copied into a private temporary folder (owner-only), opened there so that pending write-ahead-log content is read, and the copy is deleted.
    The source is never changed. A corrupt database raises sqlite3.Error; a database without the table is empty."""
    tmp = tempfile.mkdtemp(prefix="hist-vscdb-")
    try:
        os.chmod(tmp, 0o700)
        dst = os.path.join(tmp, "db")
        shutil.copyfile(path, dst)
        wal = path + "-wal"
        if os.path.isfile(wal):
            shutil.copyfile(wal, dst + "-wal")
        con = sqlite3.connect(dst)
        try:
            cur = con.execute("SELECT value FROM ItemTable WHERE key = ?", ("interactive.sessions",))
            row = cur.fetchone()
        except sqlite3.OperationalError as e:
            if "no such table" in str(e):
                return [], None
            raise
        finally:
            con.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if not row or row[0] is None:
        return [], None
    val = row[0]
    text = val.decode("utf-8", "replace") if isinstance(val, bytes) else str(val)
    try:
        d = json.loads(text)
    except (ValueError, RecursionError):
        return [], None
    if isinstance(d, dict):
        d = d.get("sessions", [d]) if "requests" not in d else [d]
    return [x for x in d if isinstance(x, dict)], text


# ---------------------------------------------------------------- private copy
def _private_dir(path):
    os.makedirs(path, mode=0o700, exist_ok=True)
    os.chmod(path, 0o700)


def preserve_file(src, dest_root, rel):
    dest = os.path.join(dest_root, rel)
    d = os.path.dirname(dest)
    parts = os.path.relpath(d, dest_root).split(os.sep) if d != dest_root else []
    cur = dest_root
    _private_dir(cur)
    for p in parts:
        cur = os.path.join(cur, p)
        _private_dir(cur)
    tmp = dest + ".tmp-%d" % os.getpid()
    shutil.copyfile(src, tmp)
    os.chmod(tmp, 0o600)
    os.replace(tmp, dest)
    return dest


def preserve_text(text, dest_root, rel):
    dest = os.path.join(dest_root, rel)
    cur = dest_root
    _private_dir(cur)
    for p in os.path.dirname(rel).split(os.sep) if os.path.dirname(rel) else []:
        cur = os.path.join(cur, p)
        _private_dir(cur)
    tmp = dest + ".tmp-%d" % os.getpid()
    with open(tmp, "w") as f:
        f.write(text)
    os.chmod(tmp, 0o600)
    os.replace(tmp, dest)


def chat_dir(out):
    return os.path.join(out, "history", "copilot-chat")


def private_dir(out, label):
    return os.path.join(out, "history", "private", "vscode", label)


def load_all(out, skip_label=None):
    """Every imported request row from every label, as (label, row), time order."""
    res = []
    d = chat_dir(out)
    if os.path.isdir(d):
        for f in sorted(os.listdir(d)):
            if not f.endswith(".json") or f == (skip_label or "") + ".json":
                continue
            x = H.load_json(os.path.join(d, f))
            if isinstance(x, dict):
                for r in x.get("requests", []):
                    res.append((x.get("label"), r))
    return sorted(res, key=lambda t: (t[1]["ts_ms"], t[1]["id"]))


def import_folder(path, label, out):
    """Import one VS Code folder under a label. Returns a summary dict. Raises ImportError_ for an unreadable source (exit 2)."""
    if not label or not all(c.isalnum() or c in "-_." for c in label) or label.startswith("."):
        raise ImportError_("label must be letters, digits, dash, underscore or dot")
    label = label.lower()  # file names on a Mac ignore case: Old-Mac and old-mac are one label
    root = os.path.abspath(os.path.expanduser(path))
    if not os.path.isdir(root) or not os.access(root, os.R_OK | os.X_OK):
        raise ImportError_("source folder is missing or unreadable")
    errs = {}
    chats, dbs = find_sources(root, errs)
    other = {r["id"] for _, r in load_all(out, skip_label=label)}
    priv = private_dir(out, label)
    for d in (os.path.join(out, "history", "private"), os.path.join(out, "history", "private", "vscode")):
        _private_dir(d)  # the whole private branch is owner-only
    rows, seen = [], set()
    st = {"files": 0, "files_unreadable": 0, "sessions": 0, "requests": 0, "duplicates": 0, "no_time": 0, "bad_lines": 0,
          "vscdb_files": 0, "vscdb_sessions": 0, "preserved_files": 0, "folders_unreadable": 0, "approximate_times": 0, "system_requests": 0}

    def take(sess_rows, skipped):
        st["no_time"] += skipped
        for r in sess_rows:
            st["requests"] += 1
            if r["id"] in other or r["id"] in seen:
                st["duplicates"] += 1
                continue
            seen.add(r["id"])
            rows.append(r)
            st["approximate_times"] += 1 if r.get("approx") else 0
            st["system_requests"] += 1 if r.get("system") else 0

    for rel in chats:
        p = os.path.join(root, rel)
        try:
            sessions = read_session_file(p)
        except OSError:
            st["files_unreadable"] += 1
            continue
        st["files"] += 1
        used = False
        for sess, bad in sessions:
            st["bad_lines"] += bad
            if sess is None:
                continue
            st["sessions"] += 1
            sr, sk = session_rows(sess, os.path.splitext(os.path.basename(p))[0])
            take(sr, sk)
            used = True
        if used:
            preserve_file(p, priv, rel)
            st["preserved_files"] += 1
    for rel in dbs:
        p = os.path.join(root, rel)
        try:
            sessions, text = read_vscdb(p)
        except (sqlite3.Error, OSError):
            st["files_unreadable"] += 1
            continue
        st["vscdb_files"] += 1
        if text is None:
            continue
        for i, sess in enumerate(sessions):
            st["vscdb_sessions"] += 1
            sr, sk = session_rows(sess, "db-%s-%d" % (hashlib.sha256(rel.encode()).hexdigest()[:8], i))
            take(sr, sk)
        preserve_text(text, priv, rel + ".interactive-sessions.json")
        st["preserved_files"] += 1
    st["folders_unreadable"] = errs.get("folders", 0)
    if st["sessions"] + st["vscdb_sessions"] == 0:
        raise ImportError_("no chat sessions were found in the source (%d file(s) unreadable, %d folder(s) unreadable); nothing was written"
                           % (st["files_unreadable"], st["folders_unreadable"]))
    # merge into the stored rows of this label: an import never shrinks them
    path_out = os.path.join(chat_dir(out), label + ".json")
    old = H.load_json(path_out)
    old_rows = [r for r in (old.get("requests", []) if isinstance(old, dict) else []) if isinstance(r, dict) and "id" in r]
    merged = {r["id"]: r for r in old_rows}
    old_ids = set(merged)
    for r in rows:
        merged[r["id"]] = r
    rows_all = sorted(merged.values(), key=lambda r: (r["ts_ms"], r["id"]))
    H.atomic_json(path_out,
                  {"label": label, "about": "One row per chat request: hashed id, time in milliseconds since 1970, model name, prompt length in characters, "
                                            "elapsed milliseconds as recorded (two fields, null when absent), whether VS Code started the request itself, "
                                            "whether the time is approximate. Imports merge into this file and never remove rows. No text, no paths, no workspace names.",
                   "requests": rows_all})
    st["new_requests"] = len([r for r in rows if r["id"] not in old_ids])
    st["stored_requests"] = len(rows_all)
    st["partial"] = bool(st["files_unreadable"] or st["folders_unreadable"])
    return st
