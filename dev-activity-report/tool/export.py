"""The data file `usage-data.json` (the gathered and computed data, mildly aggregated, as lists of flat rows) and
`config.json` (a copy of the configuration used), both written next to the weeks/ and reports/ folders.
Money fields are in thousands of US dollars and are named *_usd_k. No transcript text, titles, logins or addresses."""
import datetime as dt
import json
import os

import metrics as M
import weeks as W


def k(v):
    """USD to thousands of USD, or None."""
    return None if v is None else v / 1000.0


def _g(d, *path):
    for p in path:
        if d is None:
            return None
        try:
            d = d[p]
        except (KeyError, TypeError, IndexError):
            return None
    return d


def weekly_row(w):
    ho, cy, uc, tl, eq, eff, ef = w["hands_on"], w["cycle"], w["usage"], w["tools"], w["equivalent"], w["efficiency"], w["effectiveness"]
    part = eq.get("partial")
    t = _g(w, "code", "totals") or {}
    gh = w.get("github") or {}
    row = {
        "week": w["week"], "week_start": W.week_monday(w["week"]).isoformat(), "week_hours": w["week_hours"],
        "hands_on_low_h": ho["low"], "hands_on_base_h": ho["base"], "hands_on_high_h": ho["high"],
        "typed_prompts": ef["prompts"], "human_events": ho["events"],
        "cycle_total_h": cy["total_h"], "cycle_active_h": cy["active_h"], "cycle_polling_h": cy["polling_h"],
        "cycle_top_level_h": cy["top_level_h"], "cycle_subagent_h": cy["subagent_h"], "wall_clock_h": cy["wall_clock_h"],
        "avg_concurrency": cy["avg_concurrency"], "peak_concurrency": cy["peak_concurrency"],
        "messages": uc["messages"], "input_tokens": uc["tokens"]["input"], "output_tokens": uc["tokens"]["output"],
        "cache_read_tokens": uc["tokens"]["cache_read"], "cache_write_tokens": uc["tokens"]["cache_write"],
        "list_price_cost_usd_k": k(uc["list_price_cost"]),
        "equivalent_hours_low": None if part else eq["total_hours"]["low"],
        "equivalent_hours_base": None if part else eq["total_hours"]["base"],
        "equivalent_hours_high": None if part else eq["total_hours"]["high"],
        "equivalent_cost_low_usd_k": None if part else k(eq["total_cost"]["low"]),
        "equivalent_cost_base_usd_k": None if part else k(eq["total_cost"]["base"]),
        "equivalent_cost_high_usd_k": None if part else k(eq["total_cost"]["high"]),
        "floor_cost_usd_k": k(_g(eq, "floor", "cost")),
        "merged_prs": ef["merged_prs"], "closed_unmerged_prs": ef["closed_unmerged_prs"], "prs_created": gh.get("created"),
        "merge_rate": ef["merge_rate"], "median_hours_open_to_merge": ef["median_hours_open_to_merge"], "rework_share": ef["rework_share"],
        "pr_lines_code": gh.get("lines_code"), "pr_lines_test": gh.get("lines_test"), "pr_lines_config": gh.get("lines_config"),
        "pr_lines_docs": gh.get("lines_docs"),
        "interrupts": ef["interrupts"], "denials": ef["denials"], "tool_error_rate": ef["tool_error_rate"],
        "critic_runs": ef["critic_runs"], "worker_runs": ef["worker_runs"], "active_days": ef["active_days"],
        "tool_calls": tl["calls_total"], "dispatches": tl["dispatches"], "haiku_share": tl["haiku_share"],
        "polling_calls": tl["polling_calls"], "sysadmin_calls": tl["sysadmin_calls"],
        "issues_created": t.get("issues_created"), "issues_closed": t.get("issues_closed"),
        "code_lines_touched": t.get("lines_touched"), "code_lines_deleted": t.get("lines_deleted"),
        "total_lines_of_code": t.get("loc_total"), "change_in_total_lines_of_code": t.get("loc_change"),
        "code_totals_partial": t.get("partial") if t else None,
        "active_per_hands_on": eff["active_per_hands_on"],
        "code_lines_touched_per_hands_on_hour": eff.get("lines_touched_per_hands_on_hour"),
        "list_price_per_1000_lines_touched_usd_k": k(eff.get("list_price_per_1000_lines_touched")),
        "issues_closed_per_hands_on_hour": eff.get("issues_closed_per_hands_on_hour"),
        "warnings": len(w.get("warnings", [])),
    }
    return row


def daily_usage_rows(w):
    d = w.get("daily")
    if not d:
        return []
    rows = []
    for r in d["usage"]:
        rows.append({"week": w["week"], "day": r["day"], "project": r["project"], "model": r["model"], "messages": r["messages"],
                     "input_tokens": r["input"], "output_tokens": r["output"], "cache_read_tokens": r["cache_read"],
                     "cache_write_5m_tokens": r["cache_write_5m"], "cache_write_1h_tokens": r["cache_write_1h"],
                     "list_price_cost_usd_k": k(r["cost"]), "unpriced_messages": r["unpriced_messages"],
                     "cycle_h": r["cycle_h"], "active_h": r["active_h"], "polling_h": r["polling_h"]})
    return rows


def daily_human_rows(w):
    d = w.get("daily")
    if not d:
        return []
    return [{"week": w["week"], "day": r["day"], "project": r["project"], "prompts": r["prompts"], "human_events": r["events"],
             "hands_on_base_h": r["hands_on_base_h"]} for r in d["human"]]


def tools_rows(w):
    bt = _g(w, "tools", "by_tool")
    if bt:
        return [{"week": w["week"], "tool": n, "calls_top_level": v["top_level"], "calls_subagent": v["subagent"]} for n, v in bt.items()]
    return [{"week": w["week"], "tool": n, "calls_top_level": c, "calls_subagent": None}
            for n, c in (_g(w, "tools", "top_tools") or {}).items()]


def equivalent_rows(w):
    rows = []
    for r in w["equivalent"]["rows"]:
        h, c, rate = r.get("hours"), r.get("cost"), r.get("rate")
        rows.append({"week": w["week"], "category": r["title"], "driver": r["driver"], "driver_value": r["driver_value"], "unit": r["unit"],
                     "hours_low": _g(h, "low"), "hours_base": _g(h, "base"), "hours_high": _g(h, "high"),
                     "rate_p25_usd_k_per_hour": k(_g(rate, "p25")), "rate_p50_usd_k_per_hour": k(_g(rate, "p50")),
                     "rate_p75_usd_k_per_hour": k(_g(rate, "p75")),
                     "cost_low_usd_k": k(_g(c, "low")), "cost_base_usd_k": k(_g(c, "base")), "cost_high_usd_k": k(_g(c, "high"))})
    return rows


def repo_rows(w):
    code = w.get("code")
    if not code:
        return []
    rows = []
    for r in code["repos"]:
        row = {"week": w["week"], "repo": r["repo"], "group": r["group"], "shared": r["shared"], "counted_basis": r["basis"],
               "git_status": r["git_status"], "issues_status": r["issues_status"],
               "stale": "stale" in (r["git_status"], r["issues_status"])}
        for ser in ("owner", "all"):
            for key in ("created", "closed"):
                v = r.get("issues_" + key)
                row["issues_%s_%s" % (key, ser)] = None if v is None else v[ser]
            ln = (r.get("lines") or {}).get(ser)
            for f in ("added_new", "modified", "gross_removed", "touched", "deleted"):
                row["%s_%s" % (f, ser)] = None if ln is None else ln[f]
        b = r["basis"]
        row["counted_issues_created"] = row["issues_created_" + b]
        row["counted_issues_closed"] = row["issues_closed_" + b]
        row["counted_lines_touched"] = row["touched_" + b]
        row["counted_lines_deleted"] = row["deleted_" + b]
        row["loc_start"], row["loc_end"] = r.get("loc_start"), r.get("loc_end")
        row["loc_change"] = None if r.get("loc_end") is None else r["loc_end"] - r["loc_start"]
        row["residual"] = r.get("residual")
        rows.append(row)
    return rows


def pr_rows(w):
    gh = w.get("github")
    if not gh:
        return []
    br = gh.get("by_repo")
    if br is None:
        cnt = {}
        for p in gh.get("pr_list", []):
            cnt[p["repo"]] = cnt.get(p["repo"], 0) + 1
        return [{"week": w["week"], "repo": r, "merged": n, "additions_code": None, "additions_test": None, "additions_config": None,
                 "additions_docs": None, "additions_all": None, "deletions_all": None} for r, n in sorted(cnt.items())]
    return [{"week": w["week"], "repo": r, "merged": v["merged"], "additions_code": v["code"], "additions_test": v["test"],
             "additions_config": v["config"], "additions_docs": v["docs"], "additions_all": v["additions"], "deletions_all": v["deletions"]}
            for r, v in br.items()]


def trend_rows(stored, current):
    tr = M.trend(stored, current)
    rows = []
    for r in tr["rows"]:
        conv = (lambda v: k(v)) if r["unit"] == "usd" else (lambda v: v)
        rows.append({"measure": r["name"], "unit": "usd_k" if r["unit"] == "usd" else r["unit"], "kind": r["kind"],
                     "weeks": tr["weeks"], "values": [conv(v) for v in r["values"]],
                     "all_time": conv(r["all_time"]), "all_time_weeks_used": r["all_time_weeks"],
                     "average_last_4_weeks": conv(r["avg_last4"]), "vs_last_week": r["vs_previous"],
                     "vs_prior_4_week_average": r["vs_4wk_avg"]})
    return {"all_time_from": tr["all_time_from"], "all_time_to": tr["all_time_to"], "all_time_weeks": tr["all_time_weeks"], "rows": rows}


DEFINITIONS = {
    "line": "A non-blank physical line (whitespace-only lines are ignored), in all three line measures.",
    "code_file": "A file the file_classes configuration classes as code, test or config. Documents, excluded and unclassified files are not code. No per-file cap.",
    "lines_touched": "Per hunk, with a = non-blank lines added and r = non-blank lines removed: modified = min(a, r); touched = a (added_new + modified).",
    "lines_deleted": "Per hunk: deleted = r - min(a, r), lines removed and not replaced. gross_removed = r.",
    "history": "Default branch, first-parent history, each commit diffed against its first parent with rename detection and zero context, dated by committer date in the configured time zone. A rename between code and not-code is a whole-file add or delete. Binary files are ignored. Work not on the default branch is not counted.",
    "total_lines_of_code": "Non-blank lines in all code files in the tree of the last first-parent default-branch commit before the week ended (0 before the repository existed). A level, not a flow.",
    "built_in_check": "Per repository and week: change in total lines of code = touched - gross_removed over all authors; the difference is stored as residual.",
    "issues": "Real issues only, not pull requests. Created by createdAt, closed by the last closedAt (reopened issues have none).",
    "shared_repositories": "In repositories listed as shared, lines count only when the commit author name matches the owner pattern, issues created only when the author is the owner and issues closed only when the closer is the owner. Total lines of code is the whole repository. Owner and all-author series are both stored; counted_basis says which one the totals use.",
    "pull_request_lines": "pull_requests_weekly and the equivalent-effort drivers use GitHub's per-file additions of merged pull requests (blank lines included, 1,500-line cap per file): a different count from the code lines in repo_weekly.",
    "money": "All money fields are US dollars in thousands, named *_usd_k. List-price cost is an API-price equivalent, not a bill. GSA figures are contract ceiling rates, not salaries.",
}


def number_weeks(data, first_week):
    """Put week_number next to every calendar label in the data file."""
    num = lambda l: W.week_number(l, first_week)  # noqa: E731
    for name in ("weekly", "daily_usage", "daily_human", "tools_weekly", "equivalent_weekly", "repo_weekly", "pull_requests_weekly"):
        data[name] = [dict([("week", r["week"]), ("week_number", num(r["week"]))] + [(k_, v) for k_, v in r.items() if k_ != "week"]) for r in data[name]]
    tr = data["trend"]
    if tr:
        for r in tr["rows"]:
            r["week_numbers"] = [num(l) for l in r["weeks"]]
        tr["all_time_from_number"], tr["all_time_to_number"] = num(tr["all_time_from"]), num(tr["all_time_to"])
    data["about"]["week_numbering"] = {"week_1": first_week, "week_1_starts": W.week_monday(first_week).isoformat(),
                                       "rule": "Whole calendar weeks, Monday to Sunday, counted from week 1 (the week of the first coding activity). Weeks without activity count."}
    return data


def build(stored, cfg, current):
    labels = sorted(l for l in stored if l <= current)
    ws = [stored[l] for l in labels]
    caveats = [
        "Hands-on time, work rates and typing and reading speeds are assumptions set in config.json.",
        "Transcripts cover only the folders named in the settings (sources).",
        "A value of null means not available, never zero.",
    ]
    no_daily = [w["week"] for w in ws if not w.get("daily")]
    if no_daily:
        caveats.append("Weeks stored before the daily rows existed have none in daily_usage and daily_human: %s." % ", ".join(no_daily))
    no_code = [w["week"] for w in ws if not w.get("code")]
    if no_code:
        caveats.append("Weeks without code and issue data: %s." % ", ".join(no_code))
    partial = [w["week"] for w in ws if (_g(w, "code", "totals") or {}).get("partial")]
    if partial:
        caveats.append("Weeks whose code or issue totals leave out a repository that could not be read: %s." % ", ".join(partial))
    return number_weeks({
        "about": {
            "generated": dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z"),
            "weeks": labels, "first_week": labels[0] if labels else None, "last_week": labels[-1] if labels else None,
            "time_zone": cfg["timezone"],
            "units": {"money": "US dollars in thousands (fields end _usd_k)", "hours": "hours", "lines": "non-blank lines", "tokens": "tokens"},
            "definitions": DEFINITIONS,
            "sources": ["Claude Code transcripts (counts, lengths, timestamps, model and project names only)",
                        "GitHub through gh: merged pull requests, issues, git history of the default branches",
                        "GSA CALC+ ceiling-rate snapshot", "config.json prices and rates"],
            "caveats": caveats,
            "sections": ["weekly", "daily_usage", "daily_human", "tools_weekly", "equivalent_weekly", "repo_weekly",
                         "pull_requests_weekly", "trend"],
        },
        "weekly": [weekly_row(w) for w in ws],
        "daily_usage": [r for w in ws for r in daily_usage_rows(w)],
        "daily_human": [r for w in ws for r in daily_human_rows(w)],
        "tools_weekly": [r for w in ws for r in tools_rows(w)],
        "equivalent_weekly": [r for w in ws for r in equivalent_rows(w)],
        "repo_weekly": [r for w in ws for r in repo_rows(w)],
        "pull_requests_weekly": [r for w in ws for r in pr_rows(w)],
        "trend": trend_rows(stored, current) if labels else None,
    }, cfg["week_numbering"]["first_week"])


def config_copy(cfg):
    c = {"_note": "A copy of the configuration this run used. The originals are config.json and config.private.json next to the scripts; edit those, not this copy."}
    c.update((k, v) for k, v in cfg.items() if k not in ("out", "_about", "_about_local"))
    return c


def write(out, cfg, stored, current, save_json):
    """Atomic writes (save_json is the module's atomic writer)."""
    if not stored:
        return None
    current = current if current in stored else max(stored)
    data = build(stored, cfg, current)
    p = os.path.join(out, "usage-data.json")
    save_json(p, data)
    save_json(os.path.join(out, "config.json"), config_copy(cfg))
    return p
