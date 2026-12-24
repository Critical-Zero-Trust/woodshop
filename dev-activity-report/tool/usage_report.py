#!/usr/bin/env python3
"""Development Activity Report, weekly. Python 3.9, standard library only. See ../README.md and docs/methodology.html."""
import argparse
import fcntl
import datetime as dt
import glob
import json
import os
import sys
import time
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import code_metrics as CM  # noqa: E402
import collect as C  # noqa: E402
import copilot_import as CI  # noqa: E402
import export as X  # noqa: E402
import history as HI  # noqa: E402
import history_fetch as HF  # noqa: E402
import methodology as MT  # noqa: E402
import github as G  # noqa: E402
import metrics as M  # noqa: E402
import public_page as PP  # noqa: E402
import rates as R  # noqa: E402
import render as RN  # noqa: E402
import save_data as SD  # noqa: E402
import settings as ST  # noqa: E402
import weeks as W  # noqa: E402

def load_config(path=None):
    return ST.load(path)


def acquire_lock(out):
    """One run at a time per output folder. An fcntl lock goes away with the process, so a killed run never leaves a stale lock.
    Returns the open file (keep it open) or None when another run holds it."""
    os.makedirs(out, exist_ok=True)
    os.chmod(out, 0o700)
    f = open(os.path.join(out, ".run.lock"), "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def week_path(out, label):
    return os.path.join(out, "weeks", label + ".json")


def report_path(out, label):
    return os.path.join(out, "reports", label + ".html")


def atomic_write(path, text):
    """Write to a temporary file in the same folder, then rename: a kill mid-write never leaves a broken file."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.tmp-%d" % (path, os.getpid())
    try:
        with open(tmp, "w") as f:
            f.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def save_json(path, obj):
    atomic_write(path, json.dumps(obj, indent=1, sort_keys=False) + "\n")


def load_weeks(out):
    res = {}
    for p in glob.glob(os.path.join(out, "weeks", "*.json")):
        try:
            with open(p) as f:
                d = json.load(f)
            if not _FIRST_WEEK[0] or d["week"] >= _FIRST_WEEK[0]:  # stored before week 1 was moved: kept, not used
                res[d["week"]] = d
        except (OSError, ValueError, KeyError):
            continue
    return res


def write_exports(out, cfg, stored, label):
    """usage-data.json and the config copy, next to weeks/ and reports/. Rewritten atomically on every run, backfill and render."""
    return X.write(out, cfg, stored, max(stored) if stored else label, save_json)  # all stored weeks, whichever page was rendered


_HIST_MONTHS = [18]


def cfg_history_months():
    return _HIST_MONTHS[0]


_FIRST_WEEK = [None]  # week 1 of the report numbering, set from the configuration in main


def render_one(out, label, stored=None):
    stored = stored or load_weeks(out)
    if label not in stored:
        raise SystemExit("no stored data for %s in %s" % (label, out))
    tr = M.trend(stored, label)
    hd = HI.load_history(out)
    page = RN.render_week(stored[label], tr, hd, int(cfg_history_months()), _FIRST_WEEK[0])
    p = report_path(out, label)
    atomic_write(p, page)
    return p


EXIT_OK, EXIT_REFUSED, EXIT_DEGRADED = 0, 2, 3


def render_public(cfg, out, label, folder, first_week):
    """Write FOLDER/index.html, the page without private details, or refuse and write nothing. The stored data is only read."""
    stored = load_weeks(out)
    if label not in stored:
        print("REFUSED: no stored data for %s" % label, file=sys.stderr)
        return EXIT_REFUSED
    real_out, real_to = os.path.realpath(out), os.path.realpath(folder)
    if real_to == real_out or real_to.startswith(real_out + os.sep):
        print("REFUSED: the public page must not be written into the data folder", file=sys.stderr)
        return EXIT_REFUSED
    try:
        page = PP.build(stored[label], M.trend(stored, label), HI.load_history(out), cfg, first_week)
    except PP.Refused as ex:
        print("REFUSED: %s" % ex, file=sys.stderr)
        return EXIT_REFUSED
    os.makedirs(folder, exist_ok=True)
    p = os.path.join(folder, "index.html")
    atomic_write(p, page)
    print("wrote", p)
    return EXIT_OK


def weeks_to_run(out, tz, now=None, window=4, first_week=None):
    """Default `run`: the last complete week, plus any of the previous complete weeks (window in total) that has no stored file."""
    import datetime as _dt
    last = W.last_complete_week(tz, now)
    mon = W.week_monday(last)
    cands = []
    for i in range(window - 1, -1, -1):
        iso = (mon - _dt.timedelta(days=7 * i)).isocalendar()
        cands.append(W.week_label(iso[0], iso[1]))
    cands = [w for w in cands if w == last or not first_week or w >= first_week]  # nothing before week 1
    return [w for w in cands if w == last or not os.path.exists(week_path(out, w))]


def weekly_history_step(cfg, out, tz, use_github, done):
    """After `run` or `backfill`: refresh the current and previous billing month, rebuild history-data.json and render the pages again
    so they carry the section. A failure here warns and degrades (exit 3); it never stops or damages the weekly report."""
    if "history" not in cfg:
        return EXIT_OK
    data, hc, msgs = HI.safe_build(cfg, out, tz, use_github=use_github, light=True, progress=False)
    for m in msgs:
        print("history: " + m, file=sys.stderr)
    if hc == EXIT_REFUSED:
        return EXIT_OK  # no repository list yet: the history has nothing to read, and that is not a weekly failure
    if hc == EXIT_DEGRADED and data and (data.get("about") or {}).get("permission_only_degraded"):
        print("history: WARNING: missing GitHub permission (the user scope) is the only problem; it is shown on the page and does not change the exit status", file=sys.stderr)
        hc = EXIT_OK
    if data:
        try:
            stored = load_weeks(out)
            for l in done:
                render_one(out, l, stored)
        except Exception as ex:  # noqa: BLE001
            print("history: pages could not be re-rendered (%s)" % type(ex).__name__, file=sys.stderr)
            return EXIT_DEGRADED
    return hc


def get_github(label, cfg, tz, out, use_github, now=None):
    """Returns (raw_or_None, info). Stored GitHub data is never replaced by null.
    info: error (category or None), source (live, cache, stale, none, skipped), keep_stored (bool)."""
    import datetime as _dt
    now = now or _dt.datetime.now(tz)
    cache = G.load_cache(out, label)
    week_end = _dt.datetime.fromtimestamp(W.week_bounds(label, tz)[1], tz)
    if cache is not None and (now - week_end).days >= cfg.get("github_cache_days", 14):
        return cache, {"error": None, "source": "cache"}
    if not use_github:
        if cache is not None:
            return cache, {"error": None, "source": "cache"}
        return None, {"error": "skipped", "source": "skipped"}
    try:
        raw = G.fetch_week(label, cfg, tz)
    except G.GhError as ex:
        cat = ex.category
    except Exception:  # anything else is reported as a category too, never as raw text
        cat = "other"
    else:
        save_json(G.cache_path(out, label), raw)
        return raw, {"error": None, "source": "live"}
    if cache is not None:
        cache = dict(cache, stale=True, stale_since=cache.get("fetched"))
        return cache, {"error": cat, "source": "stale"}
    stored = None
    try:
        with open(week_path(out, label)) as f:
            stored = json.load(f)
    except (OSError, ValueError):
        pass
    if stored and stored.get("github"):
        return None, {"error": cat, "source": "none", "keep_stored": True}
    return None, {"error": cat, "source": "none"}


def repair_weeks(cfg, out, use_github=True, progress=True, skip=(), memo=None):
    """Refresh only the code and issue data (no transcripts) of every stored week that has none or has partial or stale data.
    One pass over the clones serves all such weeks. Returns (labels repaired, exit status)."""
    tz = ZoneInfo(cfg["timezone"])
    stored = load_weeks(out)
    labels = sorted(l for l, w in stored.items() if l not in skip and CM.needs_repair(w))
    if not labels:
        return [], EXIT_OK
    blocks, degraded = CM.gather(cfg, out, labels, tz, refresh=use_github, progress=progress,
                                 stored={l: stored[l].get("code") for l in labels}, memo=memo)
    done = []
    for l in labels:
        blk = blocks.get(l)
        if not blk:
            continue
        old = (stored[l].get("code") or {}).get("totals") or {}
        w = M.apply_code(stored[l], blk, cfg)
        save_json(week_path(out, l), w)
        done.append(l)
    stored = load_weeks(out)
    for l in done:
        render_one(out, l, stored)
    if done:
        write_exports(out, cfg, stored, max(stored))
    print("code data refreshed for %d stored week(s): %s" % (len(done), ", ".join(done) if done else "-"), file=sys.stderr)
    return done, (EXIT_DEGRADED if degraded and use_github else EXIT_OK)


def build_weeks(labels, cfg, out, use_github=True, progress=True, memo=None):
    """Collect once, compute each label, write. Returns (written_labels, report_paths, exit_status)."""
    labels = sorted(labels)
    tz = ZoneInfo(cfg["timezone"])
    lo = W.week_bounds(labels[0], tz)[0]
    hi = W.week_bounds(labels[-1], tz)[1]
    t0 = time.time()
    col = C.collect(cfg, lo, hi, progress=progress)
    print("collected %d files in %.0f s: %d messages, %d tool calls, %d human events, %d credited gaps, %d unreadable, %d bad lines" % (
        col.files, time.time() - t0, len(col.usage), len(col.tools), len(col.humans), len(col.gaps), len(col.errors), col.bad), file=sys.stderr)
    if col.files == 0:
        print("REFUSED: no transcript files found in the configured sources; nothing written.", file=sys.stderr)
        return [], [], EXIT_REFUSED
    if not col.usage:
        print("REFUSED: transcript files found but no messages in the requested weeks; nothing written.", file=sys.stderr)
        return [], [], EXIT_REFUSED
    split = M.split_by_week(col, labels, tz)
    t1 = time.time()
    prior = load_weeks(out)
    code_blocks, code_degraded = CM.gather(cfg, out, labels, tz, refresh=use_github, progress=progress,
                                           stored={l: (prior.get(l) or {}).get("code") for l in labels}, memo=memo)
    print("code and issue measures: %d weeks in %.0f s%s" % (len(code_blocks), time.time() - t1, " (degraded)" if code_degraded else ""), file=sys.stderr)
    snap = R.load(HERE)
    rates = snap["rates"] if snap else None
    done = []
    status = EXIT_OK
    for label in labels:
        data = split[label]
        if not data["usage"]:
            print("  %s: no messages in this week; not written" % label, file=sys.stderr)
            if label == labels[-1]:  # an earlier week without work is normal
                status = max(status, EXIT_REFUSED if len(labels) == 1 else EXIT_DEGRADED)
            continue
        gh, info = get_github(label, cfg, tz, out, use_github)
        if info.get("keep_stored"):
            print("  %s: GitHub unavailable (%s) and stored week has GitHub data without a cache; stored file kept" % (label, info["error"]), file=sys.stderr)
            status = max(status, EXIT_DEGRADED)
            continue
        code = code_blocks.get(label)
        kept_code = False
        if code is None:
            try:
                with open(week_path(out, label)) as f:
                    old = json.load(f)
                if old.get("code"):
                    code, kept_code = old["code"], True
            except (OSError, ValueError):
                pass
        w = M.compute_week(label, data, cfg, tz, rates, gh, code)
        if kept_code:
            w["warnings"].append("Code and issue data could not be gathered this time; the figures are from an earlier run.")
        w["generated"] = dt.datetime.now(tz).strftime("%Y-%m-%d %H:%M %Z")
        w["rates_fetched"] = snap["fetched"] if snap else None
        w["github_error"] = info["error"]          # a category: missing, auth, network, rate limit, other, skipped
        w["github_source"] = info["source"]
        w["files_scanned"] = col.files
        w["files_unreadable"] = len(col.errors)
        w["bad_lines"] = col.bad
        if gh and gh.get("notes"):
            w["warnings"].extend(gh["notes"])
        if info["source"] == "stale":
            w["warnings"].append("GitHub could not be refreshed (%s); the pull-request data is from %s." % (info["error"], gh.get("fetched")))
        if col.errors:
            w["warnings"].append("%d transcript file(s) could not be read; numbers may be low." % len(col.errors))
        if col.bad:
            w["warnings"].append("%d transcript line(s) could not be parsed and were skipped." % col.bad)
        if not snap:
            w["warnings"].append("GSA rate snapshot missing: run `rates --refresh`.")
        if not w["hands_on"]["invariant_ok"]:
            w["warnings"].append("Hands-on invariant failed (low <= base <= high <= week hours).")
        save_json(week_path(out, label), w)
        done.append(label)
        if (info["error"] and info["error"] != "skipped") or col.errors or col.bad:
            status = max(status, EXIT_DEGRADED)
        if code_degraded and use_github:
            status = max(status, EXIT_DEGRADED)
        print("  %s hands-on %.1f h  cycle %.1f h  cost $%.0f  merged %s" % (
            label, w["hands_on"]["base"], w["cycle"]["total_h"], w["usage"]["list_price_cost"],
            w["effectiveness"]["merged_prs"]), file=sys.stderr)
    stored = load_weeks(out)
    paths = [render_one(out, l, stored) for l in done]
    if done:
        write_exports(out, cfg, stored, done[-1])
    return done, paths, status


PRIVACY_PATTERNS = [("gmail", __import__("re").compile(r"gmail", 2)),
                    ("e-mail domain", __import__("re").compile(r"@[A-Za-z0-9-]+\.[A-Za-z]{2,}")),
                    ("home path", __import__("re").compile(r"/Users" r"/|/home/[A-Za-z]")),
                    ("temp path", __import__("re").compile(r"private-tmp", 2))]


def privacy_scan(out):
    """Scan every stored JSON and page under out. Returns [(file, pattern name)]; empty means clean."""
    hits = []
    for dp, dn, fn in os.walk(out):
        dn[:] = [d for d in dn if not (dp == out and d == "repos") and not (dp == os.path.join(out, "history") and d == "private")]
        # the bare git clones are inputs, and history/private holds copied chat files (prompts): both are excluded by design
        for f in fn:
            if not f.endswith((".json", ".html")):
                continue
            p = os.path.join(dp, f)
            with open(p, errors="replace") as fh:
                text = fh.read()
            for name, rx in PRIVACY_PATTERNS:
                if rx.search(text):
                    hits.append((os.path.relpath(p, out), name))
    return hits


def tail_cost(path, nbytes=4 << 20):
    """Last cost-state record of a transcript, read from the end of the file."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            f.seek(max(0, size - nbytes))
            chunk = f.read().decode("utf-8", "replace")
    except OSError:
        return None
    last = None
    for line in chunk.splitlines():
        if '"type":"cost-state"' in line:
            last = line
    if last is None:
        return None
    try:
        return json.loads(last)
    except ValueError:
        return None


def verify_prices(cfg, limit=None):
    """Recompute cost from modelUsage with config prices; print ratio per model."""
    files = C.discover(cfg["sources"], 0)
    files = [f for f in files if "/subagents/" not in f[0]]
    agg = {}
    n_sessions = used = 0
    for rel, p, _ in files:
        d = tail_cost(p)
        if not d or not isinstance(d.get("modelUsage"), dict):
            continue
        n_sessions += 1
        for raw, mu in d["modelUsage"].items():
            m = C.normalize_model(raw)
            cw5, cw1 = mu.get("cacheCreationEphemeral5mInputTokens", 0), mu.get("cacheCreationEphemeral1hInputTokens", 0)
            if cw5 + cw1 != mu.get("cacheCreationInputTokens", 0):
                continue  # split does not cover all cache writes
            if m not in cfg["prices"] or not mu.get("costUSD"):
                a = agg.setdefault(m, {"calc": 0.0, "rep": 0.0, "n": 0, "unpriced": m not in cfg["prices"]})
                a["n"] += 1
                if m in cfg["prices"]:
                    pass
                continue
            calc = M.token_cost(m, mu.get("inputTokens", 0), mu.get("outputTokens", 0), mu.get("cacheReadInputTokens", 0), cw5, cw1, cfg)
            a = agg.setdefault(m, {"calc": 0.0, "flat": 0.0, "rep": 0.0, "n": 0, "unpriced": False})
            a["flat"] += M.token_cost(m, mu.get("inputTokens", 0), mu.get("outputTokens", 0), mu.get("cacheReadInputTokens", 0), cw5, cw1, cfg, long_rule=False)
            a["calc"] += calc
            a["rep"] += mu["costUSD"]
            a["n"] += 1
            used += 1
    print("cost-state sessions found: %d; model entries compared: %d" % (n_sessions, used))
    print("(cost-state totals are per session, so the per-message long-prompt rule cannot be applied exactly; the last column")
    print(" shows the ratio with the rule switched off. For models without that rule both ratios are the same.)")
    print("%-14s %8s %12s %12s %8s %10s" % ("model", "entries", "recomputed", "reported", "ratio", "no-long-rule"))
    for m, a in sorted(agg.items()):
        if a["unpriced"]:
            print("%-14s %8d %12s %12s %8s" % (m, a["n"], "no price", "-", "-"))
        elif a["rep"]:
            print("%-14s %8d %12.2f %12.2f %8.3f %10.3f" % (m, a["n"], a["calc"], a["rep"], a["calc"] / a["rep"], a["flat"] / a["rep"]))
        else:
            print("%-14s %8d %12.2f %12.2f %8s" % (m, a["n"], a["calc"], a["rep"], "n/a"))
    return agg


def main(argv=None):
    os.umask(0o077)  # the stored data names private repositories: for this user only
    ap = argparse.ArgumentParser(prog="usage_report.py")
    ap.add_argument("--config", default=None)
    ap.add_argument("--out", default=None, help="data folder; default: `out` in the settings")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "render"):
        s = sub.add_parser(name)
        s.add_argument("--week", default=None)
        if name == "run":
            s.add_argument("--no-github", action="store_true")
    b = sub.add_parser("backfill")
    b.add_argument("--from", dest="from_week", default=None)
    b.add_argument("--to", dest="to_week", default=None)
    b.add_argument("--no-github", action="store_true")
    r = sub.add_parser("rates")
    r.add_argument("--refresh", action="store_true")
    hs = sub.add_parser("history")
    hs.add_argument("--refresh-all", action="store_true")
    hs.add_argument("--no-github", action="store_true")
    hs.add_argument("--billing-file", default=None)
    ic = sub.add_parser("import-copilot")
    ic.add_argument("--path", required=True)
    ic.add_argument("--label", required=True)
    mt = sub.add_parser("methodology")
    mt.add_argument("--file", default=None)
    sd = sub.add_parser("save-data")
    sd_to = sd.add_mutually_exclusive_group(required=True)
    sd_to.add_argument("--dest", help="copy into this folder only")
    sd_to.add_argument("--pull-request", metavar="CHECKOUT", help="save through a pull request on the repository of this checkout")
    rp = sub.add_parser("render-public")
    rp.add_argument("--week", required=True)
    rp.add_argument("--to", required=True, help="folder for the public page (index.html); must be outside the data folder")
    sub.add_parser("verify-prices")
    sub.add_parser("privacy-scan")
    a = ap.parse_args(argv)
    cfg = load_config(a.config)
    tz = ZoneInfo(cfg["timezone"])
    out = os.path.abspath(os.path.expanduser(a.out or cfg.get("out") or "~/usage-report-data"))
    t0 = time.time()
    code = EXIT_OK
    lock = None
    _HIST_MONTHS[0] = cfg.get("history", {}).get("page_months", 18)
    first_week = _FIRST_WEEK[0] = cfg["week_numbering"]["first_week"]
    for name in ("week", "from_week", "to_week"):
        if getattr(a, name, None):
            try:
                setattr(a, name, W.resolve_week(getattr(a, name), first_week))
            except ValueError as ex:
                ap.error(str(ex))
    asked = [getattr(a, n, None) for n in ("week", "from_week", "to_week")] + ([W.last_complete_week(tz)] if a.cmd in ("run", "backfill") else [])
    if any(l and l < first_week for l in asked):
        print("REFUSED: a week asked for is before week 1 (%s, week_numbering.first_week in the settings); nothing was done." % first_week, file=sys.stderr)
        return EXIT_REFUSED
    if a.cmd in ("run", "backfill", "render", "history", "import-copilot", "save-data"):
        lock = acquire_lock(out)
        if lock is None:
            print("REFUSED: another run is using %s (its lock is held); nothing was done." % out, file=sys.stderr)
            return EXIT_REFUSED
    memo = {}
    done = []
    if a.cmd == "run":
        if a.week:
            labels = [a.week]
        else:
            labels = weeks_to_run(out, tz, first_week=first_week)
        done, paths, code = build_weeks(labels, cfg, out, use_github=not a.no_github, memo=memo)
        for l, p in zip(done, paths):
            print("week %d (%s): wrote" % (W.week_number(l, first_week), l), week_path(out, l), "and", p)
        if not a.week:
            _, rc = repair_weeks(cfg, out, use_github=not a.no_github, skip=set(done), memo=memo)
            code = max(code, rc)
    elif a.cmd == "backfill":
        first = a.from_week or max(cfg["first_week_default"], first_week)
        last = a.to_week or W.last_complete_week(tz)
        labels = W.week_range(first, last)
        done, paths, code = build_weeks(labels, cfg, out, use_github=not a.no_github, memo=memo)
        if done:
            print("wrote %d weeks (%d to %d; %s .. %s) under %s" % (len(done), W.week_number(done[0], first_week), W.week_number(done[-1], first_week), done[0], done[-1], out))
    if a.cmd in ("run", "backfill") and code != EXIT_REFUSED:
        code = max(code, weekly_history_step(cfg, out, tz, not a.no_github, done))
    if a.cmd == "history":
        pre = []
        if a.billing_file:
            try:
                n_rec, act_rec = HF.import_recorded(out, a.billing_file)
            except (OSError, ValueError) as ex:
                print("REFUSED: the billing file could not be used: %s; nothing was done." % ex, file=sys.stderr)
                return EXIT_REFUSED
            pre.append("recorded billing figures: %d month(s) read (%s)" % (n_rec, act_rec))
        try:
            data, hc, msgs = HI.build_history(cfg, out, tz, use_github=not a.no_github, refresh_all=a.refresh_all)
        except Exception as ex:  # noqa: BLE001  (the stored data are intact: every answer is written atomically and never replaced by less)
            print("history failed (%s: %s); stored data were not damaged." % (type(ex).__name__, str(ex)[:160]), file=sys.stderr)
            return EXIT_DEGRADED
        msgs = pre + msgs
        for m in msgs:
            print("history: " + m, file=sys.stderr)
        if data:
            print("wrote", HI.data_path(out))
            code = hc
            stored = load_weeks(out)
            for l in sorted(stored)[-1:]:
                print("re-rendered", render_one(out, l, stored))
        else:
            code = hc
    elif a.cmd == "import-copilot":
        try:
            st = CI.import_folder(a.path, a.label, out)
        except CI.ImportError_ as ex:
            print("REFUSED: %s; nothing was imported." % ex, file=sys.stderr)
            return EXIT_REFUSED
        for key in ("files", "files_unreadable", "folders_unreadable", "sessions", "requests", "new_requests", "stored_requests", "duplicates", "no_time",
                    "approximate_times", "system_requests", "bad_lines", "vscdb_files", "vscdb_sessions", "preserved_files"):
            print("%-18s %d" % (key, st[key]))
        print("wrote", os.path.join(CI.chat_dir(out), a.label.lower() + ".json"))
        if st["partial"]:
            print("WARNING: %d file(s) and %d folder(s) could not be read; rows already stored were kept and what could be read was imported."
                  % (st["files_unreadable"], st["folders_unreadable"]), file=sys.stderr)
            code = EXIT_DEGRADED
    elif a.cmd == "save-data":
        try:
            if a.dest:
                written, same, warns = SD.copy(out, os.path.abspath(os.path.expanduser(a.dest)), PRIVACY_PATTERNS, atomic_write)
                print("saved %d file(s), %d unchanged" % (len(written), same))
            else:
                url, written, warns = SD.save_by_pull_request(out, os.path.abspath(os.path.expanduser(a.pull_request)), PRIVACY_PATTERNS, atomic_write,
                                                              folder=cfg["save_data"]["folder"], auto_merge=cfg["save_data"]["auto_merge"])
                print("saved %d file(s): %s" % (len(written), url) if url else "nothing changed; no pull request")
        except (SD.SaveError, OSError) as ex:
            print("REFUSED: %s" % ex, file=sys.stderr)
            return EXIT_REFUSED
        for m in warns:
            print("WARNING: " + m, file=sys.stderr)
        code = EXIT_DEGRADED if warns else EXIT_OK
    elif a.cmd == "methodology":
        print("wrote", MT.write(ST.load(a.config, local=None), a.file))
    elif a.cmd == "render":
        label = a.week or W.last_complete_week(tz)
        stored = load_weeks(out)
        print("wrote", render_one(out, label, stored))
        write_exports(out, cfg, stored, label)
    elif a.cmd == "render-public":
        code = render_public(cfg, out, a.week, os.path.abspath(os.path.expanduser(a.to)), first_week)
    elif a.cmd == "rates":
        if a.refresh:
            snap = R.refresh(HERE, cfg)
            print("refreshed %d rates, fetched %s" % (len(snap["rates"]), snap["fetched"]))
        snap = R.load(HERE)
        if not snap:
            print("no snapshot")
        else:
            for k, v in snap["rates"].items():
                print("%-28s n=%-5d p25 %.2f  p50 %.2f  p75 %.2f  (%s)" % (v["title"], v["count"], v["p25"], v["p50"], v["p75"], v["fetched"]))
    elif a.cmd == "verify-prices":
        verify_prices(cfg)
    elif a.cmd == "privacy-scan":
        hits = privacy_scan(out)
        n = 0
        for dp, dn, fn in os.walk(out):
            dn[:] = [d for d in dn if not (dp == out and d == "repos") and not (dp == os.path.join(out, "history") and d == "private")]
            n += len(fn)
        for h in hits:
            print("MATCH %s: %s" % (h[1], h[0]))
        print("privacy scan: %d file(s) scanned, %d match(es)" % (n, len(hits)))
        code = 1 if hits else 0
    print("elapsed %.1f s" % (time.time() - t0), file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
