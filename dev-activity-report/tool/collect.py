"""Read Claude Code transcripts (jsonl) and reduce them to compact numeric events.

Nothing that is typed or generated text leaves this module: only lengths, counts, ids hashed to integers,
timestamps, model names and project names.
"""
import json
import os
import re
import sys
import zlib
from multiprocessing import Pool

import weeks as W

# bit flags on tool events
F_SYS, F_POLL, F_CRITIC, F_WORKER, F_HAIKU, F_AGENT, F_FG = 1, 2, 4, 8, 16, 32, 64

SYSREM_RE = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
PASTE_RE = re.compile(r"<pasted_content[^>]*>.*?</pasted_content>", re.S)
TAG_RE = re.compile(r"<[^>]+>")
BASH_IN_RE = re.compile(r"<bash-input>(.*?)</bash-input>", re.S)
NON_HUMAN_TURNS = {"task_notification", "scheduled", "host_synthetic", "sdk", "peer", "auto_continuation"}
DENIAL_PHRASES = ("doesn't want to proceed", "user doesn't want to take this action")
CONT_PREFIX = "This session is being continued"
INTERRUPT_PREFIX = "[Request interrupted by user"


def h64(s):
    """Stable 63-bit integer for a string id (no text kept)."""
    b = s.encode("utf-8", "replace")
    return (zlib.crc32(b) << 31) ^ zlib.adler32(b) ^ (len(b) << 55)


def project_of(rel, rules):
    """Project name from the first path component, using the ordered rules in config ("contains" -> name).
    Anything not matched is "other": folder names can carry personal data, so they are never printed."""
    top = rel.split(os.sep)[0]
    for r in rules:
        if r["contains"] in top:
            return r["name"]
    return "other"


def normalize_model(m):
    if not m:
        return None
    m = m.strip()
    m = re.sub(r"\[[^\]]*\]$", "", m)
    m = re.sub(r"-\d{8}$", "", m)
    if m.startswith("claude-"):
        m = m[len("claude-"):]
    return m


def flatten_text(content):
    if isinstance(content, str):
        return content
    out = []
    if isinstance(content, list):
        for b in content:
            if isinstance(b, dict):
                t = b.get("text")
                if isinstance(t, str):
                    out.append(t)
                c = b.get("content")
                if isinstance(c, str):
                    out.append(c)
                elif isinstance(c, list):
                    out.append(flatten_text(c))
            elif isinstance(b, str):
                out.append(b)
    return "\n".join(out)


def typed_chars(text, kind):
    t = SYSREM_RE.sub("", text)
    t = PASTE_RE.sub("", t)
    if kind == "bash":
        m = BASH_IN_RE.search(t)
        t = m.group(1) if m else TAG_RE.sub("", t)
    elif kind == "command":
        t = TAG_RE.sub(" ", t)
    return len(t.strip())


def classify_user_text(d, text, cfg_unused=None):
    """Return human-event kind for a user record that carries text, or None."""
    origin = d.get("origin")
    turn = d.get("turnOrigin")
    if turn in NON_HUMAN_TURNS:
        return None
    if d.get("isCompactSummary"):
        return None
    st = text.lstrip()
    if st.startswith(INTERRUPT_PREFIX):
        return "interrupt"
    if isinstance(origin, dict):
        if origin.get("kind") != "human":
            return None
        if st.startswith("<bash-input>"):
            return "bash"
        if st.startswith("<command-name>"):
            return "command"
        if st.startswith("<local-command") or st.startswith("<bash-stdout") or st.startswith("<task-notification"):
            return None
        return "prompt"
    # older records: no origin
    if d.get("isMeta"):
        return None
    if st.startswith("<command-name>"):
        return "command"
    if st.startswith("<") or st.startswith("[") or st.startswith(CONT_PREFIX) or not st:
        return None
    return "prompt"


def parse_file(args):
    """Reduce one transcript file. Returns a dict of compact lists."""
    path, rel, lo, hi, c = args
    project = project_of(rel, c["project_rules"])
    is_sub = (os.sep + "subagents" + os.sep) in (os.sep + rel)
    ho = c["hands_on"]
    sys_re = re.compile(c["sysadmin"]["command_regex"])
    sleep_re = re.compile(c["polling"]["sleep_regex"])
    until_re = re.compile(c["polling"]["until_regex"])
    crit_re = re.compile(c["critic_regex"], re.I)
    work_re = re.compile(c["worker_regex"])
    haiku_re = re.compile(c["haiku_regex"], re.I)
    ign = set(c["ignore_models"])
    human_wait = set(c["cycle"]["human_wait_tools"])
    poll_tools = set(c["cycle"]["polling_tools"])
    agent_tools = set(c["cycle"]["agent_tools"])
    cap = c["cycle"]["gap_cap_s"]
    sub_cap = c["cycle"]["subagent_wait_cap_s"]
    end_stops = set(c["cycle"]["end_stop_reasons"])

    usage = {}
    tools = []
    results = []
    humans = []
    timeline = []  # (ts, uuid_int, is_asst, stop_end, model, opens[(tid_int, cls)], closes[tid_int])
    cost = None
    special = {}  # tid_int -> cls ('ask','plan','agent_fg','poll')
    read_words = 0
    n_bad = 0
    queued = []          # human messages typed while Claude was busy (attachment records)
    user_text_keys = {}  # text hash -> [timestamps] of real user records
    try:
        fh = open(path, "r", encoding="utf-8", errors="replace")
    except OSError:
        return {"rel": rel, "error": "unreadable"}
    with fh:
        for line in fh:
            is_a = '"type":"assistant"' in line
            is_u = (not is_a) and '"type":"user"' in line
            if not (is_a or is_u):
                if '"queued_command"' in line and '"type":"attachment"' in line and not is_sub:
                    try:
                        d = json.loads(line)
                        at = d.get("attachment") or {}
                        org = at.get("origin")
                        ts_q = W.parse_ts(d.get("timestamp") or at.get("timestamp") or "")
                        if (at.get("type") == "queued_command" and isinstance(org, dict) and org.get("kind") == "human"
                                and ts_q is not None and lo <= ts_q < hi and d.get("uuid")):
                            pr = at.get("prompt")
                            ptxt = pr if isinstance(pr, str) else flatten_text(pr)
                            queued.append((h64(d["uuid"]), ts_q, h64(ptxt.strip()), typed_chars(ptxt, "prompt"), read_words))
                    except (ValueError, RecursionError):
                        pass
                    continue
                if '"type":"cost-state"' in line and not is_sub:
                    try:
                        d = json.loads(line)
                        cost = d
                    except (ValueError, RecursionError):
                        pass
                continue
            try:
                d = json.loads(line)
            except (ValueError, RecursionError):
                n_bad += 1
                continue
            ts = W.parse_ts(d.get("timestamp") or "")
            if ts is None:
                continue
            uid = d.get("uuid")
            uh = h64(uid) if uid else 0
            msg = d.get("message")
            if not isinstance(msg, dict):
                continue
            content = msg.get("content")
            if is_a:
                model = normalize_model(msg.get("model"))
                if model in ign:
                    model_for_gap = None
                else:
                    model_for_gap = model
                stop = msg.get("stop_reason")
                opens = []
                words = 0
                if isinstance(content, list):
                    for b in content:
                        if not isinstance(b, dict):
                            continue
                        bt = b.get("type")
                        if bt == "text":
                            words += len((b.get("text") or "").split())
                        elif bt == "tool_use":
                            tid = h64(b.get("id") or "")
                            name = b.get("name") or ""
                            inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                            flags = 0
                            urlh = 0
                            if name == "Bash":
                                cmd = inp.get("command") or ""
                                if sys_re.search(cmd):
                                    flags |= F_SYS
                                if sleep_re.search(cmd) or until_re.match(cmd):
                                    flags |= F_POLL
                                    opens.append((tid, "poll"))
                            elif name in agent_tools:
                                flags |= F_AGENT
                                st = inp.get("subagent_type") or ""
                                if crit_re.search(st):
                                    flags |= F_CRITIC
                                if work_re.search(st):
                                    flags |= F_WORKER
                                if haiku_re.search(st):
                                    flags |= F_HAIKU
                                if not inp.get("run_in_background"):
                                    flags |= F_FG
                                    opens.append((tid, "agent_fg"))
                            elif name in human_wait:
                                opens.append((tid, "ask"))
                            elif name in poll_tools:
                                flags |= F_POLL
                                opens.append((tid, "poll"))
                            elif name == "WebFetch":
                                urlh = h64(inp.get("url") or "") or 1
                            if opens and opens[-1][0] == tid:
                                special[tid] = opens[-1][1] if name not in human_wait else name
                            if lo <= ts < hi:
                                tools.append((tid, ts, name, flags, urlh))
                if not is_sub and words:
                    read_words += words
                u = msg.get("usage")
                mid = msg.get("id")
                if isinstance(u, dict) and mid and model and model not in ign and lo <= ts < hi:
                    out = u.get("output_tokens") or 0
                    cc = u.get("cache_creation") if isinstance(u.get("cache_creation"), dict) else {}
                    cw5 = cc.get("ephemeral_5m_input_tokens") or 0
                    cw1 = cc.get("ephemeral_1h_input_tokens") or 0
                    tot = u.get("cache_creation_input_tokens") or 0
                    if cw5 + cw1 < tot:
                        cw5 += tot - (cw5 + cw1)
                    stu = u.get("server_tool_use") if isinstance(u.get("server_tool_use"), dict) else {}
                    rec = (out, ts, model, u.get("input_tokens") or 0, u.get("cache_read_input_tokens") or 0,
                           cw5, cw1, stu.get("web_search_requests") or 0)
                    k = h64(mid)
                    old = usage.get(k)
                    if old is None or out > old[0]:
                        usage[k] = rec
                timeline.append((ts, uh, True, stop in end_stops, model_for_gap, opens, (), False))
            else:
                closes = []
                n_res = n_err = n_den = 0
                ask_close = None
                text = ""
                has_image = False
                if isinstance(content, list):
                    txt_parts = []
                    has_image = any(isinstance(b, dict) and b.get("type") == "image" for b in content)
                    for b in content:
                        if not isinstance(b, dict):
                            continue
                        bt = b.get("type")
                        if bt == "tool_result":
                            tid = h64(b.get("tool_use_id") or "")
                            n_res += 1
                            if tid in special:
                                closes.append(tid)
                                if special[tid] in ("AskUserQuestion", "ExitPlanMode"):
                                    ask_close = special[tid]
                            if b.get("is_error"):
                                n_err += 1
                                t = flatten_text(b.get("content"))
                                if any(p in t for p in DENIAL_PHRASES):
                                    n_den += 1
                        elif bt == "text":
                            txt_parts.append(b.get("text") or "")
                    text = "\n".join(txt_parts)
                    if has_image and not text.strip() and not n_res:
                        text = " "  # image-only prompt: a human event with no typed characters
                elif isinstance(content, str):
                    text = content
                added = removed = 0
                tur = d.get("toolUseResult")
                if isinstance(tur, dict) and "structuredPatch" in tur and lo <= ts < hi:
                    for hk in tur.get("structuredPatch") or []:
                        for ln in (hk.get("lines") or []) if isinstance(hk, dict) else []:
                            if ln.startswith("+"):
                                added += 1
                            elif ln.startswith("-"):
                                removed += 1
                if (n_res or added or removed) and lo <= ts < hi:
                    results.append((uh, ts, n_res, n_err, n_den, added, removed))
                timeline.append((ts, uh, False, False, None, (), tuple(closes), n_res == 0))
                if not is_sub and lo <= ts < hi:
                    kind = None
                    if ask_close:
                        kind = "ask" if ask_close == "AskUserQuestion" else "plan"
                        chars = 0
                    elif n_den:
                        kind, chars = "denial", 0
                    elif not n_res and text:
                        kind = classify_user_text(d, text)
                        chars = typed_chars(text, kind) if kind in ("prompt", "command", "bash") else 0
                    if kind:
                        humans.append((uh, ts, kind, chars, read_words, project))
                        read_words = 0
                    if text.strip() and not n_res:
                        user_text_keys.setdefault(h64(text.strip()), []).append(ts)
                elif not is_sub and not n_res and text:
                    # keep the reading counter honest outside the wanted range
                    if classify_user_text(d, text):
                        read_words = 0

    # second pass: credited gaps in time order
    timeline.sort(key=lambda r: r[0])
    gaps = []
    pending = {}
    last_model = None
    prev = None
    for r in timeline:
        ts, uh, is_a, stop_end, model, opens, closes, plain = r
        if prev is not None:
            pts, puh, p_is_a, p_stop, p_plain = prev
            dt_ = ts - pts
            if dt_ > 0 and lo <= pts < hi:
                classes = set(pending.values())
                if p_plain and plain:
                    pass  # a typed/meta/summary record followed by another one: nothing was running
                elif "ask" in classes:
                    pass  # human wait: not credited
                elif "agent_fg" in classes:
                    gaps.append((puh, pts, pts + min(dt_, sub_cap), 2, last_model))
                elif p_is_a and p_stop:
                    pass  # idle until next input
                else:
                    g = min(dt_, cap)
                    gaps.append((puh, pts, pts + g, 1 if "poll" in classes else 0, last_model))
        for tid in closes:
            pending.pop(tid, None)
        for tid, cls in opens:
            pending[tid] = cls
        if model:
            last_model = model
        prev = (ts, uh, is_a, stop_end, plain)
    for qh, qts, qkey, qchars, qread in queued:
        dup = any(qts - 5 <= t <= qts + 3600 for t in user_text_keys.get(qkey, ()))
        if not dup:
            humans.append((qh, qts, "prompt", qchars, qread, project))
    out = {"rel": rel, "project": project, "is_sub": is_sub, "usage": usage, "tools": tools, "results": results,
           "humans": humans, "gaps": gaps, "bad": n_bad}
    if cost is not None:
        out["cost"] = {"sessionId": cost.get("sessionId"), "total": cost.get("totalCostUSD"),
                       "modelUsage": cost.get("modelUsage"), "unknown": cost.get("hasUnknownModelCost")}
    return out


def discover(sources, lo_mtime):
    """Ordered roots; de-duplicate by relative path keeping the larger file. Returns sorted [(rel, path, size)]."""
    best = {}
    for root in sources:
        root = os.path.expanduser(root)
        if not os.path.isdir(root):
            continue
        for dp, dn, fn in os.walk(root):
            for f in fn:
                if not f.endswith(".jsonl"):
                    continue
                p = os.path.join(dp, f)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                if st.st_mtime < lo_mtime:
                    continue
                rel = os.path.relpath(p, root)
                cur = best.get(rel)
                if cur is None or st.st_size > cur[2]:
                    best[rel] = (rel, p, st.st_size)
    return [best[k] for k in sorted(best)]


class Collected:
    """Globally de-duplicated events."""

    def __init__(self):
        self.usage = {}      # mid -> rec
        self.tools = {}      # tid -> (ts,name,flags,urlh,is_sub,project)
        self.results = {}    # uuid -> (ts, n_res, n_err, n_den, added, removed, is_sub)
        self.humans = {}     # uuid -> (ts, kind, chars, read_words, project)
        self.gaps = {}       # start-uuid -> (start, end, bucket, model, is_sub, project)
        self.costs = []      # per file cost-state
        self.files = 0
        self.bad = 0
        self.errors = []

    def add(self, r):
        self.files += 1
        if "error" in r:
            self.errors.append(r["rel"])
            return
        self.bad += r["bad"]
        sub, proj = r["is_sub"], r["project"]
        for k, v in r["usage"].items():
            old = self.usage.get(k)
            if old is None or v[0] > old[0]:
                self.usage[k] = v + (sub, proj)
        for t in r["tools"]:
            if t[0] not in self.tools:
                self.tools[t[0]] = (t[1], t[2], t[3], t[4], sub, proj)
        for t in r["results"]:
            if t[0] not in self.results:
                self.results[t[0]] = (t[1], t[2], t[3], t[4], t[5], t[6], sub)
        for h in r["humans"]:
            if h[0] not in self.humans:
                self.humans[h[0]] = (h[1], h[2], h[3], h[4], h[5])
        for g in r["gaps"]:
            key = (g[0], g[1]) if g[0] else (g[1], r["rel"])
            if key not in self.gaps:
                self.gaps[key] = (g[1], g[2], g[3], g[4], sub, proj)
        if "cost" in r:
            self.costs.append(dict(r["cost"], rel=r["rel"], project=proj))


def collect(cfg, lo, hi, progress=True):
    """Collect events with lo <= ts < hi (epoch seconds)."""
    files = discover(cfg["sources"], lo - 86400)
    cc = {k: cfg[k] for k in ("hands_on", "sysadmin", "polling", "cycle", "critic_regex", "worker_regex",
                               "haiku_regex", "ignore_models", "project_rules")}
    jobs = [(p, rel, lo, hi, cc) for rel, p, _ in files]
    col = Collected()
    n = len(jobs)
    if progress:
        print("collect: %d files" % n, file=sys.stderr)
    with Pool(int(cfg.get("workers", 8))) as pool:
        for i, r in enumerate(pool.imap(parse_file, jobs, chunksize=4)):
            col.add(r)
            if progress and (i + 1) % 1000 == 0:
                print("  %d/%d" % (i + 1, n), file=sys.stderr)
    return col
