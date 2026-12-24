"""The "Before Claude Code" history: monthly measures from 2021-11 to the day before the first weekly report, plus estimates.
Python 3.9, standard library only. Read-only toward GitHub. See docs/methodology.html, "The history section".

Missing data is null (or "not available" on the page), never zero. A month before billing data exists is not available, not 0."""
import datetime as dt
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import copilot_import as CI
import github as G
import hist_common as H
import history_fetch as HF
import history_git as HG
import issues as I
import metrics as M
import rates as RT
import repos as R
import timeline as TL
import weekly_series as WS
import weeks as W

HERE = os.path.dirname(os.path.abspath(__file__))
EXIT_OK, EXIT_REFUSED, EXIT_DEGRADED = 0, 2, 3
CATEGORY_KEYS = ("software_engineer", "test_engineer", "devops_engineer", "technical_writer")


def hist_dir(out):
    return os.path.join(out, "history")


def data_path(out):
    return os.path.join(hist_dir(out), "history-data.json")


SCHEMA_VERSION = 6  # raise whenever a field the page reads is added, renamed or removed


def load_history(out):
    """The history data for the weekly page. None when there is no file. A file written by another version of the tool (or one that cannot
    be read) comes back as {"_error": message}: the page then shows one line instead of a section, and the weekly report is never stopped."""
    p = data_path(out)
    d = H.load_json(p)
    if d is None:
        if os.path.exists(p):
            return {"_error": "the history data file cannot be read; run `history` to write it again"}
        return None
    if not isinstance(d, dict) or not d.get("monthly"):
        return None
    if d.get("schema") != SCHEMA_VERSION:
        return {"_error": "the history data file was written by another version of the tool; run `history` to write it again"}
    return d


def k(v):
    return None if v is None else v / 1000.0


# ---------------------------------------------------------------- billing resolution
def resolve_billing(mo, b, first_data_month, zero_from):
    """Turn the stored answers for one month into one result. Priority:
    1. the monthly premium-request report with requests (source premium_request_monthly);
    2. the yearly usage report with premium-request lines for the month (usage_yearly, no model split);
    3. figures recorded by hand (recorded_by_hand), lowest priority: a zero from the API never beats them;
    4. a successful answer or a recorded zero with nothing in it: 0 reported, only from the first month that has data (before that: not available);
    5. nothing usable: not available."""
    m, y, rec = b.get("monthly"), b.get("yearly"), b.get("recorded")
    if m and m["requests"] > 0:
        days = m["days"] if m["days"] is not None else (y["days"] if y and y["days"] else None)
        return {"source": "premium_request_monthly", "requests": m["requests"], "gross": m["gross"], "net": m["net"],
                "by_model": m["by_model"], "days": days, "reported_zero": False}
    if y and y["requests"] > 0:
        return {"source": "usage_yearly", "requests": y["requests"], "gross": y["gross"], "net": y["net"], "by_model": None,
                "days": y["days"], "reported_zero": False}
    if rec and rec["requests"] > 0:
        return {"source": "recorded_by_hand", "requests": rec["requests"], "gross": rec.get("gross_usd"), "net": rec.get("net_usd"),
                "by_model": rec.get("by_model"), "days": None, "reported_zero": False, "observed": rec["observed"]}
    if (b.get("monthly_ok") or b.get("yearly_ok") or rec) and first_data_month and mo >= first_data_month:
        src = "premium_request_monthly" if b.get("monthly_ok") else ("usage_yearly" if b.get("yearly_ok") else "recorded_by_hand")
        out = {"source": src, "requests": 0.0, "gross": 0.0, "net": 0.0, "by_model": {}, "days": set(), "reported_zero": True,
               "caveat": bool(zero_from and mo >= zero_from)}
        if src == "recorded_by_hand":
            out["observed"] = rec["observed"]
        return out
    return None


def cut_billing(b, mo, last_day):
    """For a partial last month (the period ends before the month does): use the daily figures up to last_day when they are stored,
    otherwise keep the whole-month figure and say so. Returns (billing dict, whole_month_flag)."""
    if not b:
        return b, False
    out = dict(b)
    whole = False
    for key in ("monthly", "yearly"):
        v = b.get(key)
        if not v:
            continue
        daily = v.get("daily")
        if daily is not None:
            keep = {d: x for d, x in daily.items() if d <= last_day}
            by = {}
            for x in keep.values():
                for mk, q in (x.get("by_model") or {}).items():
                    by[mk] = by.get(mk, 0.0) + q
            out[key] = dict(v, requests=sum(x["requests"] for x in keep.values()), gross=sum(x["gross"] for x in keep.values()),
                            net=sum(x["net"] for x in keep.values()), by_model={k_: round(q, 6) for k_, q in sorted(by.items())} if key == "monthly" else v.get("by_model"),
                            days={d for d in (v.get("days") or set()) if d <= last_day} if v.get("days") is not None else None)
        else:
            whole = True
            if v.get("days") is not None:
                out[key] = dict(v, days={d for d in v["days"] if d <= last_day})
    if b.get("recorded"):
        whole = True
    return out, whole


# ---------------------------------------------------------------- aggregation
def estimate_sets(cfg):
    s = cfg["history"]["sessions"]
    return {k_: (s["gap_min"][k_], s["lead_in_min"][k_]) for k_ in ("low", "base", "high")}


def aggregate(cfg, tz, months, inp, weeks=False):
    """Pure calculation. inp keys: repos [{full, shared}], commits {full: rows or None}, stock {full: {month: [c,t,cf]} or None},
    issues {full: cache or None}, billing {month: stored-billing dict}, contrib {month: body or None}, prs {month: int or None},
    chat [{ts_ms, elapsed_ms}], rates {key: {p25,p50,p75}} or None, end (date).
    With weeks=True the periods in `months` (and the keys of stock and prs) are calendar weeks such as 2026-W51: same rules, shorter periods."""
    hc = cfg["history"]
    end = inp["end"]
    placeholders = set(hc["placeholder_epochs"])
    bulk = hc["bulk_commit_added_lines"]
    period_of = W.week_of_epoch if weeks else H.month_of_epoch
    bounds = {mo: W.week_bounds(mo, tz) if weeks else H.month_bounds(mo, tz, end) for mo in months}
    repos = sorted(inp["repos"], key=lambda r: r["full"])
    shared = {r["full"]: bool(r.get("shared")) for r in repos}
    # --- distinct commits across repositories (a sha is counted once, in the first repository by name that holds it)
    first_row = {}      # sha -> (full, row dict): the commit itself
    lines_row = {}      # sha -> (full, row dict): first-parent (landing) view, first repository where the sha is a first-parent commit
    sha_repos = {}
    raw_lines_touched = {}   # month -> commit-level lines over all repositories without de-duplication (the effect of de-duplication)
    partial_repos = []
    for r in repos:
        rows = inp["commits"].get(r["full"])
        if rows is None:
            partial_repos.append(r["full"])
            continue
        for rr in rows:
            d = HG.row_dict(rr)
            sha_repos.setdefault(d["sha"], []).append(r["full"])
            first_row.setdefault(d["sha"], (r["full"], d))
            if d["fp"] and d["sha"] not in lines_row:
                lines_row[d["sha"]] = (r["full"], d)
            if not d["merge"] and not (d["ct"] in placeholders or d["at"] in placeholders) and ((not shared[r["full"]]) or d["own"]):
                mo = period_of(d["at"], tz)
                raw_lines_touched[mo] = raw_lines_touched.get(mo, 0) + d["touched"]
    git_ok = bool(repos) and not partial_repos
    dup_shas = sum(1 for v in sha_repos.values() if len(set(v)) > 1)
    ph_commits = 0
    ph_lines = 0
    cm = {mo: {"own": set(), "ai": set(), "named": 0, "all": 0, "days": set(), "times": [], "times_nobot": []} for mo in months}
    fl = {mo: {"touched": 0, "deleted": 0, "touched_l": 0, "deleted_l": 0} for mo in months}
    eq = {mo: {"code": 0, "test": 0, "config": 0, "docs": 0, "n": 0, "bulk_n": 0, "bulk_lines": 0, "bulk": []} for mo in months}
    for sha, (full, d) in sorted(first_row.items()):
        if d["merge"]:
            continue
        is_ph = d["ct"] in placeholders or d["at"] in placeholders
        if is_ph:
            ph_commits += 1
            ph_lines += d["touched"]
            continue
        mo = period_of(d["at"], tz)
        if mo not in cm or not (bounds[mo][0] <= d["at"] < bounds[mo][1]):
            continue
        cm[mo]["all"] += 1
        if not ((not shared[full]) or d["own"]):
            continue  # a shared repository counts only the owner's own commits
        cm[mo]["own"].add(sha)
        cm[mo]["named"] += 1 if d["own"] else 0
        cm[mo]["days"].add(H.day_of_epoch(d["at"], tz))
        cm[mo]["times"].append(d["at"])
        if d["kind"] == 1:
            cm[mo]["ai"].add(sha)
        else:
            cm[mo]["times_nobot"].append(d["at"])
        fl[mo]["touched"] += d["touched"]
        fl[mo]["deleted"] += d["deleted"]
        if d["add_raw"] > bulk:
            eq[mo]["bulk_n"] += 1
            eq[mo]["bulk_lines"] += d["add_raw"]
            eq[mo]["bulk"].append({"repo": full.split("/")[1], "sha_prefix": sha[:8], "date": H.day_of_epoch(d["at"], tz), "added_lines": d["add_raw"]})
        else:
            eq[mo]["n"] += 1
            eq[mo]["code"] += d["add_code"]
            eq[mo]["test"] += d["add_test"]
            eq[mo]["config"] += d["add_config"]
            eq[mo]["docs"] += d["add_docs"]
    for sha, (full, d) in sorted(lines_row.items()):
        if d["ct"] in placeholders or d["at"] in placeholders:
            continue
        mo = period_of(d["ct"], tz)
        if mo not in fl or not (bounds[mo][0] <= d["ct"] < bounds[mo][1]):
            continue
        if (not shared[full]) or d["own"]:
            fl[mo]["touched_l"] += d["touched_l"]
            fl[mo]["deleted_l"] += d["deleted_l"]
    # --- imported Copilot chat requests
    chat = {mo: {"n": 0, "human": 0, "system": 0, "approx": 0, "days": set(), "times": []} for mo in months}
    for r in inp.get("chat") or []:
        ts = r["ts_ms"] / 1000.0
        mo = period_of(ts, tz)
        if mo in chat and bounds[mo][0] <= ts < bounds[mo][1]:
            c = chat[mo]
            c["n"] += 1
            if r.get("system"):
                c["system"] += 1  # started by VS Code itself: not a human event, not a day of work
                continue
            c["days"].add(H.day_of_epoch(ts, tz))
            c["times"].append(ts)
            c["human"] += 1
            c["approx"] += 1 if r.get("approx") else 0
    # --- sessions
    all_times = sorted(set(t for mo in months for t in cm[mo]["times"] + chat[mo]["times"]))
    nobot_times = sorted(set(t for mo in months for t in cm[mo]["times_nobot"] + chat[mo]["times"]))
    sets = estimate_sets(cfg)
    ivs = {lvl: H.session_intervals(nobot_times if lvl == "low" else all_times, g, l) for lvl, (g, l) in sets.items()}
    # --- billing
    bill_raw = inp.get("billing") or {}
    pos = [mo for mo in sorted(bill_raw) if (bill_raw[mo].get("monthly") and bill_raw[mo]["monthly"]["requests"] > 0)
           or (bill_raw[mo].get("yearly") and bill_raw[mo]["yearly"]["requests"] > 0)
           or (bill_raw[mo].get("recorded") and bill_raw[mo]["recorded"]["requests"] > 0)]
    first_data = pos[0] if pos else None
    zero_from = hc["billing"].get("zero_caveat_from")
    rates = inp.get("rates")
    sub = {"labor": {key: cfg["labor"][key] for key in hc["equivalent_categories"]}}
    wpd = cfg["words_per_doc_line"]
    # --- issues
    iss_ok = all(inp["issues"].get(r["full"]) is not None for r in repos) and bool(repos)
    iss = {mo: [0, 0] for mo in months}
    if iss_ok:
        for r in repos:
            basis_owner = shared[r["full"]]
            for created, closed, a_own, c_own in inp["issues"][r["full"]]["issues"].values():
                t = W.parse_ts(created)
                if t is not None:
                    mo = period_of(t, tz)
                    if mo in iss and bounds[mo][0] <= t < bounds[mo][1] and (a_own or not basis_owner):
                        iss[mo][0] += 1
                if closed:
                    t = W.parse_ts(closed)
                    if t is not None:
                        mo = period_of(t, tz)
                        if mo in iss and bounds[mo][0] <= t < bounds[mo][1] and (c_own or not basis_owner):
                            iss[mo][1] += 1
    # --- stock
    stock_ok = bool(repos) and all(inp["stock"].get(r["full"]) is not None for r in repos)
    rows = []
    for mo in months:
        lo, hi = bounds[mo]
        hours_in_month = (hi - lo) / 3600.0
        row = {"month": mo, "period_days": (dt.datetime.fromtimestamp(hi - 1, tz).date() - dt.datetime.fromtimestamp(lo, tz).date()).days + 1}
        # measured: git
        row["commits"] = len(cm[mo]["own"]) if git_ok else None
        row["commits_ai_builder_bots"] = len(cm[mo]["ai"]) if git_ok else None
        row["commits_other"] = (len(cm[mo]["own"]) - len(cm[mo]["ai"])) if git_ok else None
        row["commits_owner_named"] = cm[mo]["named"] if git_ok else None
        row["commits_all_authors"] = cm[mo]["all"] if git_ok else None
        row["lines_touched"] = fl[mo]["touched"] if git_ok else None
        row["lines_deleted"] = fl[mo]["deleted"] if git_ok else None
        row["lines_touched_landed"] = fl[mo]["touched_l"] if git_ok else None
        row["lines_deleted_landed"] = fl[mo]["deleted_l"] if git_ok else None
        if stock_ok:
            tot = [sum(inp["stock"][r["full"]][mo][i] for r in repos) for i in range(3)]
            row["total_lines_of_code"] = sum(tot)
            row["total_lines_by_class"] = {"code": tot[0], "test": tot[1], "config": tot[2]}
        else:
            row["total_lines_of_code"] = None
            row["total_lines_by_class"] = None
        row["issues_created"] = iss[mo][0] if iss_ok else None
        row["issues_closed"] = iss[mo][1] if iss_ok else None
        pr = (inp.get("prs") or {}).get(mo)
        row["prs_merged"] = pr
        # measured: GitHub contributions
        cb = (inp.get("contrib") or {}).get(mo)
        row["contributions_status"] = None
        if cb and cb.get("limited"):
            cb = None
            row["contributions_status"] = "not available: the sign-in lacks the user scope, so GitHub leaves private work out of the count"
        row["contributions_total"] = cb["total_commits"] if cb else None
        row["contributions_in_scope"] = cb["in_scope_commits"] if cb else None
        row["contributions_outside_scope"] = cb["outside_scope_commits"] if cb else None
        row["contributions_restricted"] = cb["restricted"] if cb else None
        row["contributions_below_commits"] = (cb["total_commits"] < len(cm[mo]["own"])) if (cb and git_ok) else None
        # measured: Copilot billing
        partial_month = not weeks and bounds[mo][1] < H.month_bounds(mo, tz)[1]
        whole_month = False
        braw = bill_raw.get(mo)
        if braw is not None and partial_month:
            braw, whole_month = cut_billing(braw, mo, H.day_of_epoch(bounds[mo][1] - 1, tz))
        rb = resolve_billing(mo, braw, first_data, zero_from) if braw is not None else None
        if rb:
            row["copilot_premium_requests"] = round(rb["requests"], 4)
            row["copilot_requests_by_model"] = rb["by_model"]
            row["copilot_list_value_usd_k"] = k(rb["gross"])
            row["copilot_billed_usd_k"] = k(rb["net"])
            row["copilot_source"] = rb["source"]
            row["copilot_source_note"] = ("recorded by hand on %s" % rb["observed"]) if rb["source"] == "recorded_by_hand" else "GitHub billing API"
            row["copilot_reported_zero"] = rb["reported_zero"]
            row["copilot_zero_caveat"] = bool(rb.get("caveat"))
            row["copilot_whole_month_figure"] = bool(whole_month and not rb["reported_zero"])
        else:
            row["copilot_whole_month_figure"] = None
            row["copilot_premium_requests"] = None
            row["copilot_requests_by_model"] = None
            row["copilot_list_value_usd_k"] = None
            row["copilot_billed_usd_k"] = None
            row["copilot_source"] = None
            row["copilot_source_note"] = None
            row["copilot_reported_zero"] = None
            row["copilot_zero_caveat"] = None
        # active days
        cdays = cm[mo]["days"]
        cop_days = set()
        known_cop = False
        if rb and rb["days"] is not None:
            cop_days |= set(rb["days"])
            known_cop = True
        if chat[mo]["n"]:
            cop_days |= chat[mo]["days"]
            known_cop = True
        row["commit_days"] = len(cdays) if git_ok else None
        row["copilot_days"] = len(cop_days) if known_cop else None
        row["active_days"] = min(len(cdays | cop_days), row["period_days"]) if git_ok else None
        row["active_days_basis"] = ("commits and Copilot requests" if known_cop else "commits only (no Copilot day data for this month)")
        # imported chat
        row["copilot_chat_requests"] = chat[mo]["n"] if chat[mo]["n"] else None
        row["copilot_chat_requests_system"] = chat[mo]["system"] if chat[mo]["n"] else None
        row["copilot_chat_times_approximate"] = chat[mo]["approx"] if chat[mo]["n"] else None
        row["copilot_running_h"] = None
        row["copilot_running_h_note"] = "not available: the chat files hold two elapsed-time fields that disagree and which one is the running time is not established"
        row["claude_cycle_h"] = None  # does not exist before Claude Code
        # estimate: hands-on
        h = {lvl: H.clip_hours(ivs[lvl], lo, hi) for lvl in ("low", "base", "high")}
        row["hours_in_month"] = round(hours_in_month, 2)
        gap = bool(partial_repos)  # commit times of an unreadable repository are missing: no estimate rather than a low one
        row["est_hands_on_low_h"] = None if gap else h["low"]
        row["est_hands_on_base_h"] = None if gap else h["base"]
        row["est_hands_on_high_h"] = None if gap else h["high"]
        row["est_hands_on_ok"] = None if gap else (h["low"] <= h["base"] + 1e-9 and h["base"] <= h["high"] + 1e-9 and h["high"] <= hours_in_month + 1e-9)
        # estimate: equivalent effort
        e = eq[mo]
        drv = {"lines_code": e["code"], "lines_test": e["test"], "lines_config": e["config"], "words_docs": e["docs"] * wpd}
        res = M.equivalent(sub, rates, drv)
        row["est_equivalent_hours_low"] = None if gap else res["total_hours"]["low"]
        row["est_equivalent_hours_base"] = None if gap else res["total_hours"]["base"]
        row["est_equivalent_hours_high"] = None if gap else res["total_hours"]["high"]
        costs = None if (res["partial"] or gap) else res["total_cost"]
        row["est_equivalent_cost_low_usd_k"] = k(costs["low"]) if costs else None
        row["est_equivalent_cost_base_usd_k"] = k(costs["base"]) if costs else None
        row["est_equivalent_cost_high_usd_k"] = k(costs["high"]) if costs else None
        row["est_equivalent_commits_used"] = None if gap else e["n"]
        row["est_equivalent_commits_bulk_excluded"] = None if gap else e["bulk_n"]
        row["est_equivalent_bulk_excluded_lines"] = None if gap else e["bulk_lines"]
        row["est_equivalent_bulk_excluded"] = [] if gap else e["bulk"]
        row["est_equivalent_drivers"] = None if gap else {"lines_code": e["code"], "lines_test": e["test"], "lines_config": e["config"], "lines_docs": e["docs"]}
        rows.append(row)
    extra = {"placeholder_commits": ph_commits, "placeholder_lines_touched": ph_lines, "duplicate_shas": dup_shas,
             "lines_touched_without_dedupe": sum(raw_lines_touched.get(mo, 0) for mo in months),
             "lines_touched_deduped": sum(fl[mo]["touched"] for mo in months),
             "partial_repos": partial_repos, "stale_repos": sorted(inp.get("stale") or []), "first_billing_month": first_data}
    return rows, extra


def first_activity(cfg, tz, repos, commits):
    """The earliest counted commit (same whose-commits rule as the commit counts, placeholder dates left out): the evidence for week 1."""
    placeholders = set(cfg["history"]["placeholder_epochs"])
    first = None
    for r in repos:
        for row in commits.get(r["full"]) or []:
            d = HG.row_dict(row)
            if d["merge"] or d["at"] in placeholders or d["ct"] in placeholders or (r.get("shared") and not d["own"]):
                continue
            first = d["at"] if first is None else min(first, d["at"])
    if first is None:
        return None
    return {"day": H.day_of_epoch(first, tz), "week": W.week_of_epoch(first, tz), "week_1_in_use": cfg["week_numbering"]["first_week"]}


def yearly_rows(monthly):
    years = sorted({r["month"][:4] for r in monthly})
    out = []

    def ssum(rs, key):
        v = [r[key] for r in rs if r.get(key) is not None]
        return sum(v) if v else None
    for y in years:
        rs = [r for r in monthly if r["month"][:4] == y]
        last = rs[-1]
        row = {"year": y, "months": len(rs), "first_month": rs[0]["month"], "last_month": last["month"]}
        for key in ("commits", "commits_ai_builder_bots", "commits_other", "commits_owner_named", "commits_all_authors", "lines_touched", "lines_deleted",
                    "lines_touched_landed", "lines_deleted_landed", "issues_created", "issues_closed", "prs_merged",
                    "contributions_total", "contributions_in_scope", "contributions_outside_scope", "commit_days", "active_days",
                    "copilot_premium_requests", "copilot_list_value_usd_k", "copilot_billed_usd_k",
                    "est_hands_on_low_h", "est_hands_on_base_h", "est_hands_on_high_h",
                    "est_equivalent_hours_low", "est_equivalent_hours_base", "est_equivalent_hours_high",
                    "est_equivalent_cost_low_usd_k", "est_equivalent_cost_base_usd_k", "est_equivalent_cost_high_usd_k",
                    "est_equivalent_commits_bulk_excluded"):
            row[key] = ssum(rs, key)
        row["total_lines_of_code_year_end"] = last["total_lines_of_code"]
        row["copilot_billing_months_available"] = sum(1 for r in rs if r["copilot_premium_requests"] is not None)
        row["copilot_chat_requests"] = ssum(rs, "copilot_chat_requests")
        out.append(row)
    return out


# ---------------------------------------------------------------- build
DEFINITIONS = {
    "period": "From the first month in the configuration to the day before the first weekly report (the Sunday before the first measured week). The last month is partial. Months follow the configured time zone.",
    "commits": "Non-merge commits reachable from each repository's default branch, dated by AUTHOR time (when the work was done), counted once even when the same sha is in several repositories. Whose commits: every commit in the owner's own repositories (agents and bots included), and only commits whose author name matches the owner pattern in shared repositories, the same rule as the weekly report. commits_ai_builder_bots is the part written by the AI app-builder accounts in history.bot_authors (labeled Lovable); commits_other is everything else; commits_owner_named is the part whose author name matches the owner pattern.",
    "commits_all_authors": "The same count for every author in every repository, shared repositories included.",
    "lines_touched": "For the history, each distinct non-merge commit is compared with its own parent and dated by AUTHOR time, so work counts when it was done, including rework inside a branch. Same line definition as the weekly report: non-blank lines added, including the new side of changed lines, in code, test and config files. Same whose-commits rule as commits. A commit in several repositories is counted once. This differs from the weekly measure, which uses first-parent landing dates; use lines_touched_landed for that view.",
    "lines_deleted": "Lines removed and not replaced, same basis as lines_touched.",
    "lines_touched_landed": "The weekly report's view for the same months: first-parent commits (merges included) compared with their first parent and dated by committer time, so a branch counts on the day it landed on the default branch. Kept for comparison with the weekly measure.",
    "lines_deleted_landed": "Lines removed and not replaced in the landed view.",
    "total_lines_of_code": "Non-blank lines in all code, test and config files in the tree of the last first-parent commit before the end of the month, summed over the repositories (same as the weekly report). A copied repository adds its lines again: the stock is NOT de-duplicated across repositories; about.stock_duplicate_effect shows the size of that effect at the end of the period.",
    "issues": "Real issues (not pull requests) created and closed in the month, same basis as the weekly report. Not available when an issue cache is missing for any repository.",
    "prs_merged": "Pull requests merged in the month whose author is the owner's login, across all of GitHub (GraphQL search count).",
    "contributions": "GitHub's own monthly count of commit contributions (contributionsCollection), split into repositories in the report's scope and everything else. Outside scope is a count only, no names. It follows GitHub's rules (default branch, email linked to the account) and can differ from the commit count.",
    "copilot_source": "premium_request_monthly and usage_yearly come from the GitHub billing API. recorded_by_hand is a figure written down from API output seen elsewhere and loaded with history --billing-file FILE (copilot_source_note names the date it was observed); it has the lowest priority, so any non-empty API answer for the month wins and an API zero never replaces it.",
    "copilot_premium_requests": "Copilot premium requests from the GitHub billing API. They are weighted by model multipliers and leave out the models included in the plan: they are NOT a count of prompts. Source premium_request_monthly is the premium-request report; usage_yearly is the yearly usage report (premium lines of the month), used when the monthly report is empty for a month the yearly report covers; it has no model split.",
    "copilot_list_value_usd_k": "Gross amount (list value) in thousands of USD. copilot_billed_usd_k is the net amount actually billed. Money fields end _usd_k.",
    "active_days": "Days with an owner commit (author time) or a Copilot request (billing day data, or an imported chat request). commit_days counts commit days alone. When a month has no Copilot day data, active_days is commit days only (see active_days_basis).",
    "est_hands_on": "ESTIMATE. Distinct sorted times of commits (same whose-commits rule as commits) and imported Copilot chat requests are grouped into work sessions: an event joins a session when it is at most G minutes after the previous one; each session starts L minutes before its first event. G and L are set low, base and high in config.json (unvalidated assumptions). Sessions are clipped to the month. Placeholder-dated commits are excluded. The low estimate leaves out commits by the AI app-builder accounts as events (a person may not have been at the keyboard); base and high include them, because such a commit answers a prompt.",
    "est_equivalent": "ESTIMATE. Added lines of commits (each distinct non-merge commit against its parent, dated by author time, same whose-commits rule as commits) by file class (per-file cap, same classes and unit rates as the weekly report), turned into hours for Software Engineer, Test Engineer, DevOps Engineer and Technical Writer and priced with the GSA rates. Driven by commits, not by merged pull requests, so it is NOT comparable with the weekly report's figure. Commits that add more lines than the bulk threshold are left out and listed.",
    "timeline": "One row per month from the start of the history to the last stored week; the changeover month has two rows. basis git: copied from monthly (hours and cost are the est_ figures). basis transcripts: hours and cost come from the stored weeks. Commits, lines, issues and total lines use one definition throughout.",
    "weekly": "One row per calendar week (Monday to Sunday) from the week of the first month to the last stored week, for the chart. Commits, lines, issues and total lines use the same calculation as monthly, with weeks as periods. Up to the last day of the history, hands-on hours are the est_hands_on estimate and pull requests are counted by merge day; after it both, and Claude working hours, come from the stored weeks.",
    "not_available": "Claude cycle hours do not exist before Claude Code. Copilot running hours are not available: the chat files hold two elapsed fields that disagree and which one is the running time is not established. A missing value is null, never zero; months before billing data exists are not available, not 0.",
}


def build_history(cfg, out, tz, today=None, use_github=True, refresh_all=False, gh_bin=None, login=None, rest_runner=None, gql=None,
                  git_bin=None, progress=True, now=None, light=False, billing_file=None):
    """Fetch (unless use_github is False), scan, aggregate and write <out>/history/history-data.json.
    Returns (data or None, status, messages)."""
    hc = cfg["history"]
    today = today or dt.datetime.now(tz).date()
    end = H.history_end(cfg)
    start = max(hc["start_month"], W.week_monday(cfg["week_numbering"]["first_week"]).strftime("%Y-%m"))  # nothing before week 1
    start = min(start, H.month_key(end.year, end.month))  # week 1 can begin on the 1st: the month before it is then the only one
    months = H.month_range(start, H.month_key(end.year, end.month))
    msgs = []
    status = EXIT_OK
    reasons = []      # why the run is degraded: "permission" (the sign-in lacks a scope) or "other"
    notices = []      # sentences shown on the page and in the data file
    limited = False
    git_bin = git_bin or R.resolve_git(cfg)
    try:
        repos = CMload(out, cfg)
    except FileNotFoundError:
        return None, EXIT_REFUSED, ["no repository list at %s: run `backfill` (or `run`) once so the clones exist" % os.path.join(out, "code", "repos.json")]
    if gh_bin is None and use_github:
        try:
            gh_bin = G.resolve_gh(cfg)
            login = login or G.login(cfg, gh_bin)
        except G.GhError as ex:
            msgs.append("GitHub could not be used (%s); stored answers are used" % ex.category)
            use_github = False
            status = EXIT_DEGRADED
    if billing_file:
        n, act = HF.import_recorded(out, billing_file, now)
        msgs.append("recorded billing figures: %d month(s) read (%s)" % (n, act))
    fetch_info = {"billing": None, "github": None}
    if use_github:
        limited = HF.lacks_user_scope(HF.token_scopes(gh_bin, rest_runner))
        scope = {r["full"] for r in repos}
        t0 = time.time()
        b = HF.fetch_billing(cfg, out, gh_bin, login, today, refresh_all=refresh_all, runner=rest_runner, now=now, light=light)
        fetch_info["billing"] = b
        if b["unavailable"]:
            msgs.append("billing not available from GitHub (%s); stored billing answers are used" % b["unavailable"])
            status = EXIT_DEGRADED
            reasons.append("permission" if b["unavailable"] == "auth" else "other")
            if b["unavailable"] == "auth":
                notices.append("Copilot billing could not be fetched: the GitHub sign-in lacks the user scope (the owner adds it with gh auth refresh -s user). Stored and recorded figures are used.")
        elif b["errors"]:
            msgs.append("%d billing call(s) failed (%s)" % (len(b["errors"]), ", ".join(sorted(set(b["errors"].values())))))
            status = EXIT_DEGRADED
            reasons.append("other")
        g = ({"calls": 0, "errors": {}} if light else
             HF.fetch_github_counts(cfg, out, gh_bin, login, tz, months, today, scope, refresh_all=refresh_all, gql=gql, now=now, limited=limited))
        fetch_info["github"] = g
        if g["errors"]:
            msgs.append("%d GitHub count call(s) failed (%s)" % (len(g["errors"]), ", ".join(sorted(set(g["errors"].values())))))
            status = EXIT_DEGRADED
            reasons.append("other")
        if limited:
            msgs.append("the sign-in lacks the user scope: GitHub contribution counts leave out private work and are shown as not available")
            status = EXIT_DEGRADED
            reasons.append("permission")
            notices.append("GitHub contribution counts are not available: the sign-in lacks the user scope, and without it GitHub silently leaves private work out.")
        if progress:
            print("history: fetched %d billing and %d GitHub calls in %.0f s" % (b["calls"], g["calls"], time.time() - t0), file=sys.stderr)
    # --- git
    t0 = time.time()
    commits, stock, blobs_end = {}, {}, {}
    botlike = {}
    stale = []
    boundaries = [(mo, H.month_bounds(mo, tz, end)[1]) for mo in months]
    final_epoch = boundaries[-1][1]
    # the month-by-month table goes on to the last stored week; "@" keeps the changeover month's two month-end counts apart
    stored = {l: x for l, x in TL.stored_weeks(out).items() if l >= cfg["week_numbering"]["first_week"]}
    last = TL.last_day(stored, end)
    months2 = TL.since_months(end, last) if last else []
    boundaries += [("@" + mo, H.month_bounds(mo, tz, last)[1]) for mo in months2]

    week_labels = WS.labels(months[0], last or end, cfg["week_numbering"]["first_week"])
    boundaries += [(l, W.week_bounds(l, tz)[1]) for l in week_labels]

    def one(repo):
        try:
            c = HG.scan_repo(cfg, tz, out, repo, git_bin)
        except (R.GitError, OSError, ValueError):
            c = HG.stale_rows(out, repo["full"]) or {"status": "missing", "rows": []}
        s = HG.stock_for_repo(cfg, tz, out, repo, git_bin, boundaries, final_epoch) if c["status"] in ("ok", "empty") else {"status": "missing", "stock": None, "blobs": []}
        return repo["full"], c, s
    with ThreadPoolExecutor(max_workers=int(cfg["code_repos"].get("workers", 4))) as ex:
        for full, c, s in ex.map(one, repos):
            commits[full] = c["rows"] if c["status"] in ("ok", "empty", "stale") else None
            if c["status"] == "stale":
                stale.append(full)
            for nm, n in (c.get("botlike") or {}).items():
                botlike[nm] = botlike.get(nm, 0) + n
            stock[full] = s["stock"]
            blobs_end[full] = s["blobs"]
    missing = sorted(f for f, v in commits.items() if v is None)
    if missing:
        msgs.append("no usable clone and no stored rows for: %s; commit, line, hours and stock figures are not available" % ", ".join(m.split("/")[1] for m in missing))
        notices.append("%d repository(ies) could not be read and have no stored commit data, so the commit-based figures (commits, lines, active days, hours) are not available rather than shown low." % len(missing))
        status = max(status, EXIT_DEGRADED)
    if stale:
        msgs.append("clone not readable for: %s; the last stored commit rows were used (stale)" % ", ".join(m.split("/")[1] for m in sorted(stale)))
        notices.append("%d repository(ies) could not be read this time; their last stored commit data are used, so recent work in them may be missing. Total lines of code is not available while a clone is unreadable." % len(stale))
        status = max(status, EXIT_DEGRADED)
    if progress:
        print("history: read %d repositories in %.0f s" % (len(repos), time.time() - t0), file=sys.stderr)
    issues = {r["full"]: (lambda c: c if c.get("fetched") else None)(I.load_cache(out, r["full"])) for r in repos}
    recorded = HF.recorded_by_month(out)
    billing = {mo: HF.month_from_billing(out, mo, recorded) for mo in months}
    contrib, prs = {}, {}
    for mo in months:
        a = H.load_json(os.path.join(HF.gh_dir(out), "contrib-%s.json" % mo))
        contrib[mo] = ({"limited": True} if HF.is_limited(a) else a["body"]) if isinstance(a, dict) and a.get("status") == "ok" else None
        a = H.load_json(os.path.join(HF.gh_dir(out), "prs-%s.json" % mo))
        prs[mo] = a["body"]["count"] if isinstance(a, dict) and a.get("status") == "ok" else None
    chat = [r for _, r in CI.load_all(out)]
    snap = RT.load(HERE)
    inp = {"repos": repos, "commits": commits, "stock": stock, "issues": issues, "billing": billing, "contrib": contrib, "prs": prs,
           "chat": chat, "rates": snap["rates"] if snap else None, "end": end, "stale": stale}
    monthly, extra = aggregate(cfg, tz, months, inp)
    measured = []
    if months2:
        inp2 = dict(inp, end=last, billing={}, contrib={}, prs={},
                    stock={f: (None if s is None else {mo: s["@" + mo] for mo in months2}) for f, s in stock.items()})
        measured, _ = aggregate(cfg, tz, months2, inp2)
    bodies = {}
    for y in sorted({H.parse_month(mo)[0] for mo in months2}):
        a = HF.stored_ok(HF._bfile(out, HF.job_name("usage_year", y)))
        bodies[y] = a["body"] if a else None
    timeline = TL.build(out, tz, monthly, measured, stored, end, last, bodies)
    by_week, _ = aggregate(cfg, tz, week_labels, dict(inp, end=last or end, billing={}, contrib={}, prs={}), weeks=True)
    weekly = WS.build(out, tz, by_week, stored, prs, end)
    # duplicate content at the end of the period
    seen, tot_all, tot_distinct = set(), 0, 0
    for full in sorted(blobs_end):
        for sha, c, n in blobs_end[full]:
            tot_all += n
            if sha not in seen:
                seen.add(sha)
                tot_distinct += n
    stock_effect = {"sum_over_repositories": tot_all, "distinct_file_contents": tot_distinct, "difference": tot_all - tot_distinct}
    activity = first_activity(cfg, tz, repos, commits)
    if activity and activity["week"] != activity["week_1_in_use"]:
        msgs.append("WARNING: week numbers start at %s but the earliest counted commit is in %s; set week_numbering.first_week to that week before the first report is issued, then run `backfill`" % (activity["week_1_in_use"], activity["week"]))
    flags = H.rejected_flags(os.path.join(hist_dir(out), "raw"))
    if flags:
        msgs.append("%d stored answer(s) were kept over a worse new answer; see about.flags" % len(flags))
    imports = sorted(f[:-5] for f in os.listdir(CI.chat_dir(out))) if os.path.isdir(CI.chat_dir(out)) else []
    caveats = [
        "Estimates (hands-on hours, equivalent hours and cost) are assumptions, always shown as low, base and high, and are labelled estimate. They are not measurements.",
        "The equivalent estimate is driven by added lines in counted commits (every author in the owner's own repositories, AI app-builder accounts included) and is not comparable with the weekly report's pull-request-based figure.",
        "Copilot premium requests are weighted by model multipliers and leave out included models. They are not a count of prompts.",
        "Commits are counted by default-branch reachability; work never merged to a default branch, and repositories outside the report's scope, are missing. The contribution columns show how much sits outside the scope.",
        "Commits and lines count every author in the owner's own repositories (AI app-builder and other bot accounts included) and only the owner in shared repositories. The AI app-builder share is reported separately (commits_ai_builder_bots).",
        "Lines touched are measured per commit against its parent and dated by author time; this differs from the weekly measure (landing dates) and counts rework inside a branch. The landed view is kept as lines_touched_landed.",
        "A missing value is null, never zero. Months before billing data exists are not available, not 0.",
        "GitHub's billing API keeps 24 months only: stored answers (history/raw/billing) are the long-term record.",
    ]
    if extra["placeholder_commits"]:
        caveats.append("%d commit(s) carry a placeholder date (%s) and are left out of dated counts, sessions and the equivalent estimate (%d lines touched are undated)."
                       % (extra["placeholder_commits"], ", ".join(dt.datetime.fromtimestamp(e, dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC") for e in hc["placeholder_epochs"]), extra["placeholder_lines_touched"]))
    below = [r["month"] for r in monthly if r.get("contributions_below_commits")]
    if below:
        caveats.append("In %d month(s) GitHub's own contribution count is lower than the owner commits found in the clones. GitHub counts only commits whose e-mail address is linked to the account and that it attributes to the user, so its count (and the outside-scope figure) is a lower bound for those months." % len(below))
    if not imports:
        caveats.append("No VS Code Copilot chat history has been imported (python3 usage_report.py import-copilot): Copilot running hours are not available and chat requests do not enter the sessions or active days.")
    data = {
        "schema": SCHEMA_VERSION,
        "about": {
            "generated": dt.datetime.now(tz).strftime("%Y-%m-%d %H:%M %Z"),
            "period": {"first_month": months[0], "last_month": months[-1], "last_day": end.isoformat(), "months": len(months)},
            "time_zone": cfg["timezone"],
            "units": {"money": "US dollars in thousands (fields end _usd_k)", "hours": "hours", "lines": "non-blank lines"},
            "definitions": DEFINITIONS,
            "estimate_settings": {"sessions_gap_min": hc["sessions"]["gap_min"], "sessions_lead_in_min": hc["sessions"]["lead_in_min"],
                                  "sessions_note": hc["sessions"]["note"], "bulk_commit_added_lines": hc["bulk_commit_added_lines"],
                                  "equivalent_categories": hc["equivalent_categories"], "placeholder_epochs": hc["placeholder_epochs"]},
            "sources": ["git history of the stored clones of the repositories in scope (no names, e-mail addresses or messages kept)",
                        "GitHub billing API (Copilot premium requests), GraphQL contribution and pull-request counts, issue caches",
                        "GSA CALC+ ceiling-rate snapshot", "imported VS Code Copilot chat files (counts and times only)"],
            "caveats": caveats,
            "first_activity": activity,
            "placeholder_commits": extra["placeholder_commits"],
            "duplicate_shas_in_several_repositories": extra["duplicate_shas"],
            "lines_touched_dedupe_effect": {"without_dedupe": extra["lines_touched_without_dedupe"], "deduped": extra["lines_touched_deduped"]},
            "stock_duplicate_effect": stock_effect,
            "repositories_without_clone": sorted(set(extra["partial_repos"] + missing)),
            "repositories_using_stored_rows": extra["stale_repos"],
            "first_month_with_billing_data": extra["first_billing_month"],
            "imported_chat_labels": imports,
            "flags": flags,
            "notices": notices + (["GitHub contribution counts are not available for some months: they were fetched with a sign-in that lacks the user scope."]
                                  if any(r.get("contributions_status") for r in monthly) and not limited else []),
            "permission_only_degraded": bool(reasons) and all(x == "permission" for x in reasons),
            "bot_authors": {"configured": [{"label": g["label"], "names": g["names"]} for g in hc["bot_authors"]],
                            "bot_like_accounts_found": dict(sorted(botlike.items()))},
            "recorded_billing_months": sorted(recorded),
            "sections": ["monthly", "yearly", "timeline", "weekly"],
        },
        "monthly": monthly,
        "yearly": yearly_rows(monthly),
        "timeline": timeline,
        "weekly": weekly,
    }
    H.atomic_json(data_path(out), data)
    return data, status, msgs


def CMload(out, cfg):
    p = os.path.join(out, "code", "repos.json")
    with open(p) as f:
        lst = json.load(f)
    ex = cfg["code_repos"].get("exclude", [])
    return [r for r in lst if r["full"] not in ex and r["full"].split("/")[1] not in ex]


def safe_build(cfg, out, tz, **kw):
    """The weekly integration: any failure is a warning, never an exception that stops or damages the weekly report."""
    try:
        data, status, msgs = build_history(cfg, out, tz, **kw)
        return data, status, msgs
    except Exception as ex:  # noqa: BLE001  (a history failure must never stop the weekly report)
        return None, EXIT_DEGRADED, ["history failed (%s); the weekly report is not affected" % type(ex).__name__]
