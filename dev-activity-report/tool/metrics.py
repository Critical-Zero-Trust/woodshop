"""Turn de-duplicated events into the weekly numbers. Pure functions: no file or network access."""
import bisect
import statistics
from collections import defaultdict

import collect as C
import weeks as W


# ---------------------------------------------------------------- prices
def price_for(model, cfg):
    return cfg["prices"].get(model)


def token_cost(model, inp, out, cr, cw5, cw1, cfg, long_rule=True):
    """USD list-price equivalent for one message, or None when the model has no configured price."""
    p = price_for(model, cfg)
    if p is None:
        return None
    pin, pout = p["input"], p["output"]
    pread = p.get("cache_read", pin * cfg["cache_read_mult"])
    pw5 = pin * cfg["cache_write_5m_mult"]
    pw1 = pin * cfg["cache_write_1h_mult"]
    mult = 1.0
    thr = p.get("long_prompt_tokens")
    if long_rule and thr and (inp + cr + cw5 + cw1) > thr:
        mult = float(p.get("long_prompt_multiplier", 1))
    return mult * (inp * pin + out * pout + cr * pread + cw5 * pw5 + cw1 * pw1) / 1e6


# ---------------------------------------------------------------- week splitting
def split_by_week(col, labels, tz):
    """Distribute de-duplicated events into week buckets using the local-time week boundaries."""
    starts, ends = [], []
    for l in labels:
        a, b = W.week_bounds(l, tz)
        starts.append(a)
        ends.append(b)

    def idx(ts):
        i = bisect.bisect_right(starts, ts) - 1
        if i < 0 or ts >= ends[i]:
            return None
        return i

    out = {l: {"usage": [], "tools": [], "results": [], "humans": [], "gaps": []} for l in labels}
    for rec in col.usage.values():
        i = idx(rec[1])
        if i is not None:
            out[labels[i]]["usage"].append(rec)
    for rec in col.tools.values():
        i = idx(rec[0])
        if i is not None:
            out[labels[i]]["tools"].append(rec)
    for rec in col.results.values():
        i = idx(rec[0])
        if i is not None:
            out[labels[i]]["results"].append(rec)
    for rec in col.humans.values():
        i = idx(rec[0])
        if i is not None:
            out[labels[i]]["humans"].append(rec)
    for rec in col.gaps.values():
        i = idx(rec[0])
        if i is not None:
            out[labels[i]]["gaps"].append(rec)
    return out


# ---------------------------------------------------------------- interval helpers
def merge(iv):
    iv = sorted(iv)
    out = []
    for a, b in iv:
        if b <= a:
            continue
        if out and a <= out[-1][1]:
            if b > out[-1][1]:
                out[-1][1] = b
        else:
            out.append([a, b])
    return out


def total(iv):
    return sum(b - a for a, b in iv)


def split_days(merged, day_starts, day_labels):
    """Seconds of merged intervals per local day."""
    res = defaultdict(float)
    for a, b in merged:
        i = max(bisect.bisect_right(day_starts, a) - 1, 0)
        while i < len(day_starts):
            ds = day_starts[i]
            de = day_starts[i + 1] if i + 1 < len(day_starts) else float("inf")
            if ds >= b:
                break
            lo, hi = max(a, ds), min(b, de)
            if hi > lo:
                res[day_labels[i]] += hi - lo
            i += 1
    return res


def exclusive_by_key(events):
    """events: list of (start, end, key). Attribute the union to keys so that overlap is counted once.
    Events are taken in end-time order; each gets the part of its interval not already covered."""
    segs = []  # disjoint, sorted
    res = defaultdict(float)
    for a, b, key in sorted(events, key=lambda e: (e[1], e[0])):
        if b <= a:
            continue
        covered = 0.0
        i = len(segs) - 1
        while i >= 0 and segs[i][1] > a:
            lo, hi = max(a, segs[i][0]), min(b, segs[i][1])
            if hi > lo:
                covered += hi - lo
            i -= 1
        res[key] += (b - a) - covered
        # merge [a,b] into segs
        j = len(segs)
        while j > 0 and segs[j - 1][1] >= a:
            j -= 1
        na, nb = a, b
        k = j
        while k < len(segs) and segs[k][0] <= nb:
            na = min(na, segs[k][0])
            nb = max(nb, segs[k][1])
            k += 1
        segs[j:k] = [[na, nb]]
    return res


def exclusive_pieces(events):
    """Same attribution as exclusive_by_key, but returns the disjoint pieces (start, end, key): each event gets the part
    of its interval not already covered by an earlier-ending event. The lengths per key add up to exclusive_by_key."""
    segs = []  # disjoint, sorted
    pieces = []
    for a, b, key in sorted(events, key=lambda e: (e[1], e[0])):
        if b <= a:
            continue
        cur = a
        overl = [sg for sg in segs if sg[1] > a and sg[0] < b]
        for sa, sb in overl:
            if sa > cur:
                pieces.append((cur, sa, key))
            cur = max(cur, sb)
        if cur < b:
            pieces.append((cur, b, key))
        j = 0
        while j < len(segs) and segs[j][1] < a:
            j += 1
        na, nb = a, b
        k = j
        while k < len(segs) and segs[k][0] <= nb:
            na = min(na, segs[k][0])
            nb = max(nb, segs[k][1])
            k += 1
        segs[j:k] = [[na, nb]]
    return pieces


# ---------------------------------------------------------------- A. hands-on
def hands_on(humans, label, cfg, tz):
    a, b = W.week_bounds(label, tz)
    ho = cfg["hands_on"]
    cpm, wpm = ho["typing_chars_per_min"], ho["reading_words_per_min"]
    ccap, rcap, ov = ho["compose_cap_min"] * 60, ho["read_cap_min"] * 60, ho["overhead_s"]
    low, base, ev_base = [], [], []
    kinds = defaultdict(int)
    chars_total = 0
    sum_c = sum_r = sum_o = 0.0
    prev_ts = None
    limited = 0
    for ts, kind, chars, rw, proj in sorted(humans, key=lambda h: h[0]):
        compose = min(chars / cpm * 60.0, ccap)
        if prev_ts is not None and ts - prev_ts < compose:
            compose = max(ts - prev_ts, 0.0)  # cannot type for longer than has passed since the last human event
            limited += 1
        prev_ts = ts
        read = min(rw / wpm * 60.0, rcap)
        sum_c += compose
        sum_r += read
        sum_o += ov
        s_low = max(ts - (compose + ov), a)
        s_base = max(ts - (compose + read + ov), a)
        low.append([s_low, ts])
        base.append([s_base, ts])
        ev_base.append((s_base, ts, proj))
        kinds[kind] += 1
        chars_total += chars
    m_low, m_base = merge(low), merge(base)
    # high: join base segments whose idle gap is at most block_gap
    gap = ho["block_gap_min"] * 60
    blocks = []
    for s, e in m_base:
        if blocks and s - blocks[-1][1] <= gap:
            blocks[-1][1] = max(blocks[-1][1], e)
        else:
            blocks.append([s, e])
    # day boundaries (local midnight)
    days = W.day_ranges(label, tz)
    day_labels = [d[0] for d in days]
    day_starts = [d[1].timestamp() for d in days]
    by_day = {}
    dl, db, dh = split_days(m_low, day_starts, day_labels), split_days(m_base, day_starts, day_labels), split_days(blocks, day_starts, day_labels)
    for d in day_labels:
        by_day[d] = {"low": dl.get(d, 0) / 3600, "base": db.get(d, 0) / 3600, "high": dh.get(d, 0) / 3600}
    by_proj = {k: v / 3600 for k, v in exclusive_by_key(ev_base).items()}
    by_day_proj = defaultdict(lambda: defaultdict(float))
    for pa, pb, pk in exclusive_pieces(ev_base):
        for d, sec in split_days([[pa, pb]], day_starts, day_labels).items():
            by_day_proj[d][pk] += sec / 3600
    wk_h = (b - a) / 3600
    res = {
        "low": total(m_low) / 3600, "base": total(m_base) / 3600, "high": total(blocks) / 3600,
        "week_hours": wk_h, "events": len(humans), "events_by_kind": dict(kinds), "typed_chars": chars_total,
        "by_day": by_day, "by_day_project": {d: dict(v) for d, v in sorted(by_day_proj.items())}, "by_project": dict(sorted(by_proj.items(), key=lambda kv: -kv[1])),
        "typing_limited_events": limited,
    }
    tot_c = sum_c + sum_r + sum_o
    res["shares"] = {"typing": sum_c / tot_c if tot_c else None, "reading": sum_r / tot_c if tot_c else None,
                     "overhead": sum_o / tot_c if tot_c else None}
    res["invariant_ok"] = bool(res["low"] <= res["base"] + 1e-9 and res["base"] <= res["high"] + 1e-9 and res["high"] <= wk_h + 1e-9)
    return res


# ---------------------------------------------------------------- B. cycle
def cycle(gaps, label, cfg, tz):
    cap = cfg["cycle"]["gap_cap_s"]
    ivs = []
    tot = top = sub = poll = 0.0
    wait_sub = 0.0
    by_proj = defaultdict(float)
    by_model = defaultdict(float)
    by_model_active = defaultdict(float)
    bins = defaultdict(float)
    for start, end, bucket, model, is_sub, proj in gaps:
        d = end - start
        if bucket == 2:
            wait_sub += d
            continue
        ivs.append((start, end))
        tot += d
        if is_sub:
            sub += d
        else:
            top += d
        if bucket == 1:
            poll += d
        by_proj[proj] += d
        by_model[model or "unknown"] += d
        if bucket != 1:
            by_model_active[model or "unknown"] += d
        # thread-seconds per minute bin
        t = start
        while t < end:
            k = int(t // 60)
            nxt = min(end, (k + 1) * 60)
            bins[k] += nxt - t
            t = nxt
    merged = merge([list(i) for i in ivs])
    wall = total(merged)
    # peak concurrency by sweep
    ev = []
    for s, e in ivs:
        ev.append((s, 1))
        ev.append((e, -1))
    ev.sort(key=lambda x: (x[0], x[1]))
    cur = peak = 0
    for _, dlt in ev:
        cur += dlt
        peak = max(peak, cur)
    win = int(cfg["cycle"]["peak_window_min"])
    best = 0.0
    if bins:
        ks = sorted(bins)
        lo_k, hi_k = ks[0], ks[-1]
        run = 0.0
        q = []
        for k in range(lo_k, hi_k + 1):
            v = bins.get(k, 0.0)
            q.append(v)
            run += v
            if len(q) > win:
                run -= q.pop(0)
            best = max(best, run)
    sustained = best / (win * 60.0)  # average number of threads over the best window
    return {
        "total_h": tot / 3600, "top_level_h": top / 3600, "subagent_h": sub / 3600,
        "wall_clock_h": wall / 3600, "avg_concurrency": (tot / wall) if wall else 0.0,
        "peak_concurrency": peak, "peak_sustained": sustained, "peak_window_min": win,
        "polling_h": poll / 3600, "active_h": (tot - poll) / 3600,
        "by_model_active": {k: v / 3600 for k, v in by_model_active.items()}, "waiting_on_subagent_h": wait_sub / 3600,
        "by_project": {k: v / 3600 for k, v in sorted(by_proj.items(), key=lambda kv: -kv[1])},
        "by_model": {k: v / 3600 for k, v in sorted(by_model.items(), key=lambda kv: -kv[1])},
        "gap_cap_s": cap, "gaps": len(ivs),
    }


# ---------------------------------------------------------------- usage and cost
def usage_cost(usage, cfg):
    by = defaultdict(lambda: {"messages": 0, "input": 0, "output": 0, "cache_read": 0, "cache_write_5m": 0,
                              "cache_write_1h": 0, "cost": 0.0, "priced": True})
    unknown = set()
    web = 0
    for out, ts, model, inp, cr, cw5, cw1, ws, sub, proj in usage:
        m = by[model]
        m["messages"] += 1
        m["input"] += inp
        m["output"] += out
        m["cache_read"] += cr
        m["cache_write_5m"] += cw5
        m["cache_write_1h"] += cw1
        web += ws
        c = token_cost(model, inp, out, cr, cw5, cw1, cfg)
        if c is None:
            m["priced"] = False
            unknown.add(model)
        else:
            m["cost"] += c
    tot_cost = sum(v["cost"] for v in by.values())
    inp = sum(v["input"] for v in by.values())
    cr = sum(v["cache_read"] for v in by.values())
    cw = sum(v["cache_write_5m"] + v["cache_write_1h"] for v in by.values())
    denom = inp + cr + cw
    return {
        "by_model": {k: dict(v) for k, v in sorted(by.items(), key=lambda kv: -kv[1]["cost"])},
        "list_price_cost": tot_cost, "unknown_models": sorted(unknown),
        "tokens": {"input": inp, "output": sum(v["output"] for v in by.values()), "cache_read": cr, "cache_write": cw},
        "cache_read_share_of_input": (cr / denom) if denom else None,
        "messages": sum(v["messages"] for v in by.values()), "web_search_requests": web,
    }


# ---------------------------------------------------------------- tools
def by_tool(top, sub):
    """Calls per tool name. Tools from connected servers (names starting mcp__) carry the server's name, which can be
    private, so they are added together under one label."""
    res = defaultdict(lambda: {"top_level": 0, "subagent": 0})
    for src, key in ((top, "top_level"), (sub, "subagent")):
        for k, v in src.items():
            res["mcp (all connected servers)" if k.startswith("mcp__") else k][key] += v
    return {k: dict(res[k]) for k in sorted(res)}


def tools_summary(tools, results):
    top = defaultdict(int)
    sub = defaultdict(int)
    f = defaultdict(int)
    urls = set()
    searches = 0
    for ts, name, flags, urlh, is_sub, proj in tools:
        (sub if is_sub else top)[name] += 1
        if flags & C.F_SYS:
            f["sysadmin"] += 1
        if flags & C.F_POLL:
            f["polling"] += 1
            if not is_sub:
                f["polling_top"] += 1
        if flags & C.F_AGENT:
            f["dispatches"] += 1
        if flags & C.F_CRITIC:
            f["critic"] += 1
        if flags & C.F_WORKER:
            f["worker"] += 1
        if flags & C.F_HAIKU:
            f["haiku"] += 1
        if urlh:
            urls.add(urlh)
        if name == "WebSearch":
            searches += 1
    n_res = sum(r[1] for r in results)
    n_err = sum(r[2] for r in results)
    n_den = sum(r[3] for r in results)
    added = sum(r[4] for r in results)
    removed = sum(r[5] for r in results)
    t_top, t_sub = sum(top.values()), sum(sub.values())
    return {
        "calls_top_level": t_top, "calls_subagent": t_sub, "calls_total": t_top + t_sub,
        "bash_top_level": top.get("Bash", 0), "bash_subagent": sub.get("Bash", 0),
        "orchestrator_bash_share": (top.get("Bash", 0) / t_top) if t_top else None,
        "top_tools": dict(sorted(top.items(), key=lambda kv: -kv[1])[:12]),
        "by_tool": by_tool(top, sub),
        "dispatches": f["dispatches"], "critic_runs": f["critic"], "worker_runs": f["worker"], "haiku_dispatches": f["haiku"],
        "haiku_share": (f["haiku"] / f["dispatches"]) if f["dispatches"] else None,
        "critic_per_worker": (f["critic"] / f["worker"]) if f["worker"] else None,
        "polling_calls": f["polling"], "polling_calls_top_level": f["polling_top"],
        "sysadmin_calls": f["sysadmin"], "distinct_urls_fetched": len(urls), "web_searches": searches,
        "tool_results": n_res, "tool_errors": n_err, "tool_error_rate": (n_err / n_res) if n_res else None,
        "permission_denials": n_den, "local_edit_lines_added": added, "local_edit_lines_removed": removed,
    }


# ---------------------------------------------------------------- file classification (GitHub PR files)
def classify_path(path, cfg):
    """Return one of: excluded, docs, test, config, code, other."""
    fc = cfg["file_classes"]
    parts = path.split("/")
    base = parts[-1]
    low = path.lower()
    if base in fc["excluded_basenames"] or any(base.endswith(x) for x in fc["excluded_suffixes"]):
        # html is excluded everywhere except the allow-listed path prefixes
        if base.endswith(".html") and any(path.startswith(pfx) for pfx in fc.get("code_html_allow", [])):
            return "code"
        return "excluded"
    dirs = parts[:-1]
    if any(p in fc["excluded_dirs"] for p in dirs) or any(p.endswith(x) for p in dirs for x in fc.get("excluded_dir_suffixes", [])):
        return "excluded"
    if any(x in low for x in fc["excluded_substrings"]):
        return "excluded"
    suffix = ("." + base.rsplit(".", 1)[1]).lower() if "." in base else ""
    if suffix in fc["docs_suffixes"]:
        return "docs"
    in_test_dir = any(p in fc["test_dirs"] for p in dirs)
    test_name = any((base.startswith(p) if p.endswith("_") else (p in base)) for p in fc["test_name_patterns"])
    if suffix in fc["code_suffixes"] or suffix in fc["config_suffixes"] or base in fc["config_basenames"]:
        if in_test_dir or test_name:
            return "test"
    if ".github" in dirs or suffix in fc["config_suffixes"] or base in fc["config_basenames"] or base.startswith("Dockerfile"):
        return "config"
    if suffix in fc["code_suffixes"]:
        return "code"
    return "other"


def classify_pr_files(files, cfg):
    cap = cfg["github"]["per_file_line_cap"]
    cls = defaultdict(int)
    excluded = capped = other = 0
    for f in files:
        k = classify_path(f["path"], cfg)
        add = f.get("additions") or 0
        if k == "excluded":
            excluded += add
            continue
        if k == "other":
            other += add
            continue
        if add > cap:
            capped += add - cap
            add = cap
        cls[k] += add
    return {"code": cls["code"], "test": cls["test"], "config": cls["config"], "docs": cls["docs"],
            "excluded_lines": excluded, "capped_lines": capped, "unclassified_lines": other}


def pr_base_hours(classes, cfg):
    """Base-rate hours credited to one PR from its line classes (the four line-driven GSA rows)."""
    lab = cfg["labor"]
    return (classes["code"] / lab["software_engineer"]["rate"]["base"] + classes["test"] / lab["test_engineer"]["rate"]["base"]
            + classes["config"] / lab["devops_engineer"]["rate"]["base"]
            + classes["docs"] * cfg["words_per_doc_line"] / lab["technical_writer"]["rate"]["base"])


def github_summary(gh, cfg):
    """gh: raw dict from github.fetch_week / cache (prs carry `files`). Classification happens here, so a changed
    config can be applied to cached data without refetching."""
    prs = gh["prs"]
    s = defaultdict(int)
    hours_open = []
    rework = 0
    per_pr = []
    for p in prs:
        cls = classify_pr_files(p["files"], cfg)
        for k in ("code", "test", "config", "docs", "excluded_lines", "capped_lines", "unclassified_lines"):
            s[k] += cls[k]
        s["additions"] += p.get("additions") or 0
        s["deletions"] += p.get("deletions") or 0
        per_pr.append((pr_base_hours(cls, cfg), p))
        if p.get("createdAt") and p.get("mergedAt"):
            a, b = W.parse_ts(p["createdAt"]), W.parse_ts(p["mergedAt"])
            if a is not None and b is not None:
                hours_open.append((b - a) / 3600)
        t = (p.get("title") or "").lower()
        if t.startswith(("fix", "revert", "hotfix")):
            rework += 1
    by_repo = {}
    for p in prs:
        cls = classify_pr_files(p["files"], cfg)
        r = by_repo.setdefault(p["repo"], {"merged": 0, "code": 0, "test": 0, "config": 0, "docs": 0, "additions": 0, "deletions": 0})
        r["merged"] += 1
        for k in ("code", "test", "config", "docs"):
            r[k] += cls[k]
        r["additions"] += p.get("additions") or 0
        r["deletions"] += p.get("deletions") or 0
    n = len(prs)
    total_h = sum(h for h, _ in per_pr)
    top = [{"number": p["number"], "title": p["title"], "repo": p["repo"], "hours": h, "share_of_line_hours": (h / total_h) if total_h else None}
           for h, p in sorted(per_pr, key=lambda x: -x[0])[:5]]
    closed_unmerged = gh.get("closed_unmerged")
    merge_rate = None
    if closed_unmerged is not None and (n + closed_unmerged):
        merge_rate = n / (n + closed_unmerged)
    return {
        "merged": n, "created": gh.get("created"), "closed_unmerged": closed_unmerged, "merge_rate": merge_rate,
        "median_hours_open_to_merge": statistics.median(hours_open) if hours_open else None,
        "rework_prs": rework, "rework_share": (rework / n) if n else None,
        "lines_code": s["code"], "lines_test": s["test"], "lines_config": s["config"], "lines_docs": s["docs"],
        "words_docs": s["docs"] * cfg["words_per_doc_line"],
        "excluded_lines": s["excluded_lines"], "capped_lines": s["capped_lines"], "unclassified_lines": s["unclassified_lines"],
        "additions_all": s["additions"], "deletions_all": s["deletions"],
        "top_prs": top, "line_hours_base": total_h, "by_repo": dict(sorted(by_repo.items())),
        "fetched": gh.get("fetched"), "stale": bool(gh.get("stale")), "stale_since": gh.get("stale_since"),
        "pr_list": [{"number": p["number"], "title": p["title"], "repo": p["repo"], "mergedAt": p["mergedAt"]} for p in prs],
    }


# ---------------------------------------------------------------- C. equivalent effort
def equivalent(cfg, rates, drivers):
    """drivers: dict driver-name -> number or None. rates: snapshot dict key -> {p25,p50,p75,count,title}."""
    rows = []
    tot = {"low_h": 0.0, "base_h": 0.0, "high_h": 0.0, "low_c": 0.0, "base_c": 0.0, "high_c": 0.0}
    partial = False
    for key, spec in cfg["labor"].items():
        v = drivers.get(spec["driver"])
        r = (rates or {}).get(key)
        row = {"key": key, "title": spec["title"], "driver": spec["driver"], "driver_value": v, "unit": spec["unit"],
               "rate": r}
        if v is None:
            row["hours"] = None
            row["cost"] = None
            partial = True
            rows.append(row)
            continue
        if "rate" in spec:
            rr = spec["rate"]
            hours = {"low": v / rr["low_hours"], "base": v / rr["base"], "high": v / rr["high_hours"]}
        elif "hours_per_unit" in spec:
            hp = spec["hours_per_unit"]
            hours = {k: v * hp[k] for k in ("low", "base", "high")}
        else:
            mp = spec["minutes_per_unit"]
            hours = {k: v * mp[k] / 60.0 for k in ("low", "base", "high")}
        row["hours"] = hours
        if r:
            row["cost"] = {"low": hours["low"] * r["p25"], "base": hours["base"] * r["p50"], "high": hours["high"] * r["p75"]}
            for k in ("low", "base", "high"):
                tot[k + "_c"] += row["cost"][k]
        else:
            row["cost"] = None
            partial = True
        for k in ("low", "base", "high"):
            tot[k + "_h"] += hours[k]
        rows.append(row)
    # weighted base rate over rows that have both hours and a rate
    wh = sum(r["hours"]["base"] for r in rows if r["hours"] and r["cost"])
    wc = sum(r["cost"]["base"] for r in rows if r["hours"] and r["cost"])
    return {"rows": rows, "total_hours": {"low": tot["low_h"], "base": tot["base_h"], "high": tot["high_h"]},
            "total_cost": {"low": tot["low_c"], "base": tot["base_c"], "high": tot["high_c"]}, "partial": partial,
            "weighted_base_rate": (wc / wh) if wh else None}


# ---------------------------------------------------------------- whole week
def daily_rows(data, label, cfg, tz, ho):
    """Day x project x model usage and cycle rows, and day x project hands-on rows. The weekly figures are the sums of these rows."""
    use = {}
    for out, ts, model, inp, cr, cw5, cw1, ws, sub, proj in data["usage"]:
        k = (W.day_of_epoch(ts, tz), proj, model)
        r = use.setdefault(k, {"messages": 0, "input": 0, "output": 0, "cache_read": 0, "cache_write_5m": 0, "cache_write_1h": 0,
                               "cost": 0.0, "unpriced_messages": 0, "cycle_h": 0.0, "polling_h": 0.0})
        r["messages"] += 1
        r["input"] += inp
        r["output"] += out
        r["cache_read"] += cr
        r["cache_write_5m"] += cw5
        r["cache_write_1h"] += cw1
        c = token_cost(model, inp, out, cr, cw5, cw1, cfg)
        if c is None:
            r["unpriced_messages"] += 1
        else:
            r["cost"] += c
    for start, end, bucket, model, is_sub, proj in data["gaps"]:
        if bucket == 2:
            continue
        k = (W.day_of_epoch(start, tz), proj, model or "unknown")
        r = use.setdefault(k, {"messages": 0, "input": 0, "output": 0, "cache_read": 0, "cache_write_5m": 0, "cache_write_1h": 0,
                               "cost": 0.0, "unpriced_messages": 0, "cycle_h": 0.0, "polling_h": 0.0})
        r["cycle_h"] += (end - start) / 3600
        if bucket == 1:
            r["polling_h"] += (end - start) / 3600
    usage_rows = []
    for (day, proj, model), r in sorted(use.items()):
        row = {"day": day, "project": proj, "model": model}
        row.update(r)
        row["active_h"] = r["cycle_h"] - r["polling_h"]
        usage_rows.append(row)
    hum = {}
    for ts, kind, chars, rw, proj in data["humans"]:
        r = hum.setdefault((W.day_of_epoch(ts, tz), proj), {"prompts": 0, "events": 0, "hands_on_base_h": 0.0})
        r["events"] += 1
        if kind == "prompt":
            r["prompts"] += 1
    for day, d in ho.get("by_day_project", {}).items():
        for proj, h in d.items():
            r = hum.setdefault((day, proj), {"prompts": 0, "events": 0, "hands_on_base_h": 0.0})
            r["hands_on_base_h"] += h
    human_rows = [dict({"day": d, "project": p}, **r) for (d, p), r in sorted(hum.items())]
    return {"usage": usage_rows, "human": human_rows}


def code_effects(code, hb, cost):
    """Measures that come from the code block, and the three efficiency gains. All None when the data is not available."""
    t = (code or {}).get("totals") or {}
    lt, ic, ix, ld, loc = t.get("lines_touched"), t.get("issues_created"), t.get("issues_closed"), t.get("lines_deleted"), t.get("loc_total")
    eff = {
        "lines_touched_per_hands_on_hour": (lt / hb) if (lt is not None and hb) else None,
        "list_price_per_1000_lines_touched": (cost / (lt / 1000.0)) if (lt) else None,
        "issues_closed_per_hands_on_hour": (ix / hb) if (ix is not None and hb) else None,
    }
    effv = {"loc_by_class": t.get("loc_by_class"), "issues_created": ic, "issues_closed": ix, "lines_touched": lt, "lines_deleted": ld, "loc_total": loc,
            "loc_change": t.get("loc_change")}
    return eff, effv


def page_notes(cfg):
    """Dated notes from the config that the page prints (what the code totals contain, imports)."""
    return (cfg.get("code_repos") or {}).get("notes") or {}


def apply_code(w, code, cfg):
    """Put a (new) code block into a stored week and recompute everything derived from it. Used when only the code
    and issue data of an old week is refreshed, without reading transcripts again."""
    old = (w.get("code") or {}).get("warnings") or []
    w["warnings"] = [x for x in w.get("warnings", []) if x not in old]
    w["code"] = code
    eff, effv = code_effects(code, w["hands_on"]["base"], w["usage"]["list_price_cost"])
    w["efficiency"].update(eff)
    w["effectiveness"].update(effv)
    w["warnings"].extend((code or {}).get("warnings", []))
    w["page_notes"] = page_notes(cfg)
    return w


def compute_week(label, data, cfg, tz, rates, gh, code=None):
    """data: one entry of split_by_week. gh: github dict or None. code: block from code_metrics.gather or None."""
    warnings = []
    ho = hands_on(data["humans"], label, cfg, tz)
    cy = cycle(data["gaps"], label, cfg, tz)
    uc = usage_cost(data["usage"], cfg)
    tl = tools_summary(data["tools"], data["results"])
    if uc["unknown_models"]:
        warnings.append("No price for model(s): %s. Their cost is left out of the totals." % ", ".join(uc["unknown_models"]))
    kinds = ho["events_by_kind"]
    prompts = kinds.get("prompt", 0)
    ghs = github_summary(gh, cfg) if gh else None
    drivers = {
        "lines_code": ghs["lines_code"] if ghs else None,
        "lines_test": ghs["lines_test"] if ghs else None,
        "lines_config": ghs["lines_config"] if ghs else None,
        "words_docs": ghs["words_docs"] if ghs else None,
        "critic_runs": tl["critic_runs"],
        "research_items": tl["distinct_urls_fetched"] + tl["web_searches"],
        "sysadmin_calls": tl["sysadmin_calls"],
        "pm_items": (ghs["merged"] + tl["dispatches"]) if ghs else None,
    }
    eq = equivalent(cfg, rates, drivers)
    if eq["partial"]:
        warnings.append("Equivalent effort is partial: some drivers or rates were not available (GitHub or GSA).")
    cyc_h = cy["total_h"]
    act_h = cy["active_h"]
    eqt = eq["total_hours"]
    eq_ok = not eq["partial"]
    day_set = set()
    for ts, kind, chars, rw, proj in data["humans"]:
        day_set.add(W.day_of_epoch(ts, tz))
    for g in data["gaps"]:
        if g[2] != 2:
            day_set.add(W.day_of_epoch(g[0], tz))
    cost = uc["list_price_cost"]
    merged = ghs["merged"] if ghs else None
    hb = ho["base"]
    by_model_eff = {}
    for m, v in uc["by_model"].items():
        ch = cy["by_model_active"].get(m, 0.0)
        by_model_eff[m] = {"cost": v["cost"] if v["priced"] else None, "active_h": ch,
                           "cost_per_active_hour": (v["cost"] / ch) if (ch and v["priced"]) else None,
                           "share_of_cost": (v["cost"] / cost) if (cost and v["priced"]) else None}
    rate = eq.get("weighted_base_rate")
    eq["floor"] = {"hours": act_h, "rate": rate, "cost": (act_h * rate) if rate else None}
    code_eff, code_effv = code_effects(code, hb, cost)
    if code:
        warnings.extend(code.get("warnings", []))
    eff = {
        "active_per_hands_on": (act_h / hb) if hb else None,
        "equivalent_per_hands_on_range": ([eqt["low"] / hb, eqt["high"] / hb] if (hb and eq_ok) else None),
        "list_price_cost": cost,
        "cost_per_merged_pr": (cost / merged) if merged else None,
        "cost_per_active_hour": (cost / act_h) if act_h else None,
        "cost_per_equivalent_hour_range": ([cost / eqt["high"], cost / eqt["low"]] if (eq_ok and eqt["low"] and eqt["high"]) else None),
        "by_model": by_model_eff,
        "cache_read_share_of_input": uc["cache_read_share_of_input"],
        "orchestrator_bash_share": tl["orchestrator_bash_share"],
        "haiku_share": tl["haiku_share"],
        "polling_calls": tl["polling_calls"] if tl["calls_total"] else None,
    }
    eff.update(code_eff)
    effv = {
        "merged_prs": merged, "closed_unmerged_prs": ghs["closed_unmerged"] if ghs else None,
        "merge_rate": ghs["merge_rate"] if ghs else None,
        "median_hours_open_to_merge": ghs["median_hours_open_to_merge"] if ghs else None,
        "rework_share": ghs["rework_share"] if ghs else None,
        "prompts": prompts,
        "interrupts_per_100_prompts": (100.0 * kinds.get("interrupt", 0) / prompts) if prompts else None,
        "denials_per_100_prompts": (100.0 * tl["permission_denials"] / prompts) if prompts else None,
        "interrupts": kinds.get("interrupt", 0), "denials": tl["permission_denials"],
        "tool_error_rate": tl["tool_error_rate"],
        "critic_per_worker": tl["critic_per_worker"], "critic_runs": tl["critic_runs"], "worker_runs": tl["worker_runs"],
        "active_days": len(day_set),
    }
    effv.update(code_effv)
    return {
        "week": label, "week_hours": ho["week_hours"], "timezone": cfg["timezone"],
        "hands_on": ho, "cycle": cy, "usage": uc, "tools": tl, "github": ghs,
        "equivalent": eq, "efficiency": eff, "effectiveness": effv, "warnings": warnings,
        "targets": cfg["targets"], "code": code, "page_notes": page_notes(cfg), "daily": daily_rows(data, label, cfg, tz, ho),
    }


# ---------------------------------------------------------------- F. trend
def _code(key):
    return lambda w: ((w.get("code") or {}).get("totals") or {}).get(key)


# kind: flow = added over weeks; stock = a level at the end of the week (never added); ratio = numerator and denominator
# are added separately and divided (never an average of ratios).
TREND_FIELDS = [
    {"name": "Hands-on hours", "fn": lambda w: w["hands_on"]["base"], "unit": "h", "kind": "flow"},
    {"name": "Cycle hours", "fn": lambda w: w["cycle"]["total_h"], "unit": "h", "kind": "flow"},
    {"name": "Equivalent hours", "fn": lambda w: None if w["equivalent"]["partial"] else w["equivalent"]["total_hours"]["base"], "unit": "h", "kind": "flow"},
    {"name": "Equivalent cost ($k)", "fn": lambda w: None if w["equivalent"]["partial"] else w["equivalent"]["total_cost"]["base"], "unit": "usd", "kind": "flow"},
    {"name": "List-price cost ($k)", "fn": lambda w: w["usage"]["list_price_cost"], "unit": "usd", "kind": "flow"},
    {"name": "Merged PRs", "fn": lambda w: w["effectiveness"]["merged_prs"], "unit": "n", "kind": "flow"},
    {"name": "Prompts", "fn": lambda w: w["effectiveness"]["prompts"], "unit": "n", "kind": "flow"},
    {"name": "Issues created", "fn": _code("issues_created"), "unit": "n", "kind": "flow"},
    {"name": "Issues closed", "fn": _code("issues_closed"), "unit": "n", "kind": "flow"},
    {"name": "Code lines touched", "fn": _code("lines_touched"), "unit": "n", "kind": "flow"},
    {"name": "Code lines deleted", "fn": _code("lines_deleted"), "unit": "n", "kind": "flow"},
    {"name": "Total lines of code", "fn": _code("loc_total"), "unit": "n", "kind": "stock"},
]


def _safe(fn, w):
    try:
        return fn(w)
    except (KeyError, TypeError):
        return None


def _pct(a, b):
    return None if (a is None or b is None or b == 0) else (a - b) / b


def _agg(spec, vals, pairs=None):
    """One aggregate over a list of values (a pair list for ratio rows). Returns (value, number of weeks used)."""
    if spec["kind"] == "ratio":
        use = [(n, d) for n, d in (pairs or []) if n is not None and d]
        den = sum(d for _, d in use)
        return ((sum(n for n, _ in use) / den) if den else None), len(use)
    use = [v for v in vals if v is not None]
    if not use:
        return None, 0
    if spec["kind"] == "stock":
        return use[-1], len(use)
    return sum(use), len(use)


def _mean(vals):
    use = [v for v in vals if v is not None]
    return (sum(use) / len(use)) if use else None


def trend(weeks_data, current, fields=None):
    """weeks_data: dict label -> stored week json. Eight calendar weeks up to `current` (not earlier than the first stored week;
    a week with no stored data shows as n/a), plus two aggregates per row: all time (since the first stored week) and the average of
    the last 4 calendar weeks (the reported week and the three before it) with how many of those weeks had data."""
    fields = fields or TREND_FIELDS
    every = sorted(l for l in weeks_data if l <= current)
    first = every[0] if every else current
    cal = [l for l in W.week_range(W.week_label(*_back(current, 7)), current) if l >= first]
    labels = cal
    rows = []
    for spec in fields:
        fn = spec["fn"]
        series = [_safe(fn, weeks_data[l]) for l in every]
        pairs_all = None
        by = {}
        pairs_by = {}
        if spec["kind"] == "ratio":
            pairs_all = [(_safe(spec["num"], weeks_data[l]), _safe(spec["den"], weeks_data[l])) for l in every]
            series = [(n / d) if (n is not None and d) else None for n, d in pairs_all]
            pairs_by = dict(zip(every, pairs_all))
        by = dict(zip(every, series))
        vals = [by.get(l) for l in labels]
        cur = vals[-1] if vals else None
        prev = vals[-2] if len(vals) > 1 else None
        last4 = labels[-4:]
        prior4 = W.week_range(W.week_label(*_back(current, 4)), W.week_label(*_back(current, 1)))
        if spec["kind"] == "ratio":
            def pooled(ls):
                v, n = _agg(spec, None, [pairs_by.get(l, (None, None)) for l in ls])
                return v, n
            avg_prev4, _ = pooled(prior4)
            avg4, n4 = pooled(last4)
        else:
            avg_prev4 = _mean([by.get(l) for l in prior4])
            l4 = [by.get(l) for l in last4]
            avg4, n4 = _mean(l4), len([v for v in l4 if v is not None])
        all_time, n_all = _agg(spec, series, pairs_all)
        rows.append({"name": spec["name"], "unit": spec["unit"], "kind": spec["kind"], "values": vals,
                     "vs_previous": _pct(cur, prev), "vs_4wk_avg": _pct(cur, avg_prev4), "avg_prev4": avg_prev4,
                     "all_time": all_time, "all_time_weeks": n_all, "avg_last4": avg4, "avg_last4_weeks": n4})
    return {"weeks": labels, "rows": rows, "all_time_from": every[0] if every else None,
            "all_time_to": every[-1] if every else None, "all_time_weeks": len(every)}


def _back(label, n):
    """(year, week) n weeks before label."""
    iso = (W.week_monday(label) - __import__("datetime").timedelta(days=7 * n)).isocalendar()
    return iso[0], iso[1]
