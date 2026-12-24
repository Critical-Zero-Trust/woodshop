import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import collect as C  # noqa: E402
import metrics as M  # noqa: E402
import weeks as W  # noqa: E402

from tests.fixture_config import CFG  # noqa: E402
TZ = ZoneInfo(CFG["timezone"])
SUBCFG = {k: CFG[k] for k in ("hands_on", "sysadmin", "polling", "cycle", "critic_regex", "worker_regex", "haiku_regex", "ignore_models", "project_rules")}
WEEK = "2026-W50"
A, B = W.week_bounds(WEEK, TZ)
T0 = A + 10 * 3600  # Monday 10:00 local-ish, inside the week


def iso(ts):
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def asst(uuid, ts, mid="m1", model="claude-sonnet-5-5", out=10, inp=1, cr=0, cw5=0, cw1=0, tools=(), stop=None, text=None):
    content = []
    if text:
        content.append({"type": "text", "text": text})
    for t in tools:
        content.append({"type": "tool_use", "id": t[0], "name": t[1], "input": t[2] if len(t) > 2 else {}})
    return {"type": "assistant", "uuid": uuid, "timestamp": iso(ts), "sessionId": "s",
            "message": {"id": mid, "model": model, "role": "assistant", "content": content, "stop_reason": stop,
                        "usage": {"input_tokens": inp, "output_tokens": out, "cache_read_input_tokens": cr,
                                  "cache_creation_input_tokens": cw5 + cw1,
                                  "cache_creation": {"ephemeral_5m_input_tokens": cw5, "ephemeral_1h_input_tokens": cw1}}}}


def user(uuid, ts, text="hello", origin=None, **extra):
    d = {"type": "user", "uuid": uuid, "timestamp": iso(ts), "sessionId": "s", "message": {"role": "user", "content": text}}
    if origin is not None:
        d["origin"] = origin
    d.update(extra)
    return d


def result(uuid, ts, tid, is_error=False, text="ok"):
    return {"type": "user", "uuid": uuid, "timestamp": iso(ts), "sessionId": "s",
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": text, "is_error": is_error}]}}


class Env:
    """Writes synthetic transcripts into a temp dir and reduces them like the real collector."""

    def __init__(self, test):
        self.dir = tempfile.mkdtemp()
        test.addCleanup(lambda: __import__("shutil").rmtree(self.dir, ignore_errors=True))

    def run(self, files, lo=None, hi=None):
        col = C.Collected()
        for rel in sorted(files):
            p = os.path.join(self.dir, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as f:
                for r in files[rel]:
                    f.write(json.dumps(r, separators=(",", ":")) + "\n")
            col.add(C.parse_file((p, rel, lo or A, hi or B, SUBCFG)))
        return col

    def week(self, files):
        col = self.run(files)
        split = M.split_by_week(col, [WEEK], TZ)
        return col, split[WEEK]


class TestDedupe(unittest.TestCase):
    def test_duplicate_message_id_across_files_counts_once(self):
        env = Env(self)
        rec = [asst("u1", T0, mid="dup", out=50)]
        col, data = env.week({"-Users-x-proj/a.jsonl": rec, "-Users-x-proj/b.jsonl": rec + [asst("u1b", T0 + 1, mid="dup", out=40)]})
        self.assertEqual(len(data["usage"]), 1)
        self.assertEqual(data["usage"][0][0], 50)  # largest output_tokens kept

    def test_streamed_lines_same_message_keep_largest(self):
        env = Env(self)
        recs = [asst("u1", T0, mid="m", out=5), asst("u2", T0 + 1, mid="m", out=90), asst("u3", T0 + 2, mid="m", out=20)]
        _, data = env.week({"-Users-x-proj/a.jsonl": recs})
        self.assertEqual([r[0] for r in data["usage"]], [90])

    def test_tool_calls_dedupe_by_id(self):
        env = Env(self)
        rec = [asst("u1", T0, mid="m", tools=[("t1", "Bash", {"command": "ls"})])]
        _, data = env.week({"-Users-x-p/a.jsonl": rec, "-Users-x-p/b.jsonl": rec})
        self.assertEqual(len(data["tools"]), 1)


class TestHandsOn(unittest.TestCase):
    def test_overlapping_intervals_from_two_sessions_are_unioned(self):
        env = Env(self)
        text = "x" * 400  # 2 minutes of typing
        one = {"-Users-x-p/a.jsonl": [user("h1", T0, text, origin={"kind": "human"})]}
        _, d1 = env.week(one)
        base1 = M.hands_on(d1["humans"], WEEK, CFG, TZ)["base"]
        two = dict(one)
        two["-Users-x-p/b.jsonl"] = [user("h2", T0 + 30, text, origin={"kind": "human"})]
        _, d2 = env.week(two)
        r = M.hands_on(d2["humans"], WEEK, CFG, TZ)
        self.assertAlmostEqual(base1 * 3600, 120 + 15, places=3)
        # union: [T0-135, T0] and [T0-105, T0+30] -> 165 s, not 270 s
        self.assertAlmostEqual(r["base"] * 3600, 165, places=3)
        self.assertTrue(r["invariant_ok"])
        self.assertLessEqual(r["low"], r["base"])
        self.assertLessEqual(r["base"], r["high"])

    def test_read_time_uses_assistant_words_since_last_human_event(self):
        env = Env(self)
        words = " ".join(["w"] * 238)  # one minute
        recs = [user("h0", T0 - 10000, ".", origin={"kind": "human"}), asst("a1", T0 - 100, text=words, stop="end_turn"),
                user("h1", T0, ".", origin={"kind": "human"})]
        _, d = env.week({"-Users-x-p/a.jsonl": recs})
        h = [x for x in d["humans"] if abs(x[0] - T0) < 1][0]
        self.assertEqual(h[3], 238)
        r = M.hands_on([h], WEEK, CFG, TZ)
        self.assertAlmostEqual(r["base"] * 3600, 60 + 15 + 0.3, places=3)  # one typed character = 0.3 s
        self.assertAlmostEqual(r["low"] * 3600, 15.3, places=3)

    def test_high_joins_blocks_within_15_minutes(self):
        hum = [(T0, "prompt", 0, 0, "p"), (T0 + 600, "prompt", 0, 0, "p"), (T0 + 7200, "prompt", 0, 0, "p")]
        r = M.hands_on(hum, WEEK, CFG, TZ)
        self.assertAlmostEqual(r["base"] * 3600, 45, places=3)
        self.assertAlmostEqual(r["high"] * 3600, 600 + 15 + 15 - 15 + 15, places=3)  # block 1 spans 615 s, block 2 is 15 s

    def test_interval_crossing_week_start_is_clipped(self):
        hum = [(A + 5, "prompt", 4000, 0, "p")]
        r = M.hands_on(hum, WEEK, CFG, TZ)
        self.assertAlmostEqual(r["base"] * 3600, 5, places=3)

    def test_project_split_attributes_overlap_once(self):
        hum = [(T0, "prompt", 0, 0, "p1"), (T0 + 5, "prompt", 0, 0, "p2")]
        r = M.hands_on(hum, WEEK, CFG, TZ)
        self.assertAlmostEqual(sum(r["by_project"].values()), r["base"], places=6)


class TestHumanDetection(unittest.TestCase):
    def kinds(self, env, recs, rel="-Users-x-p/a.jsonl"):
        col = env.run({rel: recs})
        return sorted(v[1] for v in col.humans.values())

    def test_non_human_origins_excluded(self):
        env = Env(self)
        recs = [
            user("n1", T0, "<task-notification>done</task-notification>", origin={"kind": "task-notification"}, turnOrigin="task_notification"),
            user("n2", T0 + 1, "scheduled thing", origin={"kind": "task-notification"}, turnOrigin="scheduled"),
            user("n3", T0 + 2, "sdk prompt", turnOrigin="sdk"),
            user("n4", T0 + 3, "synthetic", turnOrigin="host_synthetic"),
            user("n5", T0 + 4, "peer says", turnOrigin="peer"),
            user("n6", T0 + 5, "auto", turnOrigin="auto_continuation"),
            user("n7", T0 + 6, "meta text", isMeta=True),
            user("n8", T0 + 7, "This session is being continued from a previous"),
            user("n9", T0 + 8, "<local-command-stdout>x</local-command-stdout>"),
            user("n10", T0 + 9, "summary", isCompactSummary=True),
            user("ok1", T0 + 10, "a real prompt", origin={"kind": "human"}),
            user("ok2", T0 + 11, "an older style prompt"),
        ]
        self.assertEqual(self.kinds(env, recs), ["prompt", "prompt"])

    def test_subagent_files_have_no_human_events(self):
        env = Env(self)
        recs = [user("s1", T0, "agent prompt text", origin={"kind": "human"})]
        col = env.run({"-Users-x-p/sess/subagents/agent-1.jsonl": recs})
        self.assertEqual(len(col.humans), 0)

    def test_slash_command_bash_interrupt_and_denial(self):
        env = Env(self)
        recs = [
            user("c1", T0, "<command-name>/clear</command-name>", origin={"kind": "human"}),
            user("b1", T0 + 1, "<bash-input>ls -la</bash-input>", origin={"kind": "human"}),
            {"type": "user", "uuid": "i1", "timestamp": iso(T0 + 2), "message": {"role": "user", "content": [{"type": "text", "text": "[Request interrupted by user for tool use]"}]}},
            asst("a1", T0 + 3, tools=[("tD", "Bash", {"command": "rm x"})]),
            result("d1", T0 + 4, "tD", is_error=True, text="The user doesn't want to proceed with this tool use."),
        ]
        self.assertEqual(self.kinds(env, recs), ["bash", "command", "denial", "interrupt"])

    def test_reminders_and_pasted_content_not_counted_as_typed(self):
        txt = "<system-reminder>" + "r" * 500 + "</system-reminder>hello<pasted_content id=1>" + "p" * 900 + "</pasted_content>"
        self.assertEqual(C.typed_chars(txt, "prompt"), 5)


class TestCycle(unittest.TestCase):
    def thread(self, n, start, steps=7, step=600):
        recs = []
        for i in range(steps):
            ts = start + i * step
            if i % 2 == 0:
                recs.append(asst("t%d-a%d" % (n, i), ts, mid="m%d-%d" % (n, i), tools=[("tool%d-%d" % (n, i), "Read")]))
            else:
                recs.append(result("t%d-r%d" % (n, i), ts, "tool%d-%d" % (n, i - 1)))
        return recs

    def test_eight_threads_one_hour_is_eight_cycle_hours_and_one_wall_hour(self):
        env = Env(self)
        files = {"-Users-x-p/s%d.jsonl" % n: self.thread(n, T0) for n in range(8)}
        _, d = env.week(files)
        cy = M.cycle(d["gaps"], WEEK, CFG, TZ)
        self.assertAlmostEqual(cy["total_h"], 8.0, places=6)
        self.assertAlmostEqual(cy["wall_clock_h"], 1.0, places=6)
        self.assertAlmostEqual(cy["avg_concurrency"], 8.0, places=6)
        self.assertEqual(cy["peak_concurrency"], 8)
        self.assertAlmostEqual(cy["peak_sustained"], 8.0, places=6)

    def test_end_turn_gap_not_credited(self):
        env = Env(self)
        recs = [asst("a1", T0, stop="end_turn"), user("u1", T0 + 300, "next prompt", origin={"kind": "human"}),
                asst("a2", T0 + 330, tools=[("t1", "Read")]), result("r1", T0 + 360, "t1")]
        _, d = env.week({"-Users-x-p/a.jsonl": recs})
        cy = M.cycle(d["gaps"], WEEK, CFG, TZ)
        self.assertAlmostEqual(cy["total_h"] * 3600, 30 + 30, places=3)  # user->asst 30, asst->result 30; end_turn gap skipped

    def test_ask_user_question_gap_not_credited(self):
        env = Env(self)
        recs = [asst("a1", T0, tools=[("q1", "AskUserQuestion", {"questions": []})]), result("r1", T0 + 3000, "q1"),
                asst("a2", T0 + 3030, stop="end_turn")]
        col, d = env.week({"-Users-x-p/a.jsonl": recs})
        cy = M.cycle(d["gaps"], WEEK, CFG, TZ)
        self.assertAlmostEqual(cy["total_h"] * 3600, 30, places=3)
        self.assertEqual([v[1] for v in col.humans.values()], ["ask"])

    def test_gap_capped_at_ten_minutes(self):
        env = Env(self)
        recs = [asst("a1", T0, tools=[("t1", "Bash", {"command": "make"})]), result("r1", T0 + 7200, "t1")]
        _, d = env.week({"-Users-x-p/a.jsonl": recs})
        cy = M.cycle(d["gaps"], WEEK, CFG, TZ)
        self.assertAlmostEqual(cy["total_h"] * 3600, 600, places=3)

    def test_foreground_agent_gap_goes_to_waiting_bucket(self):
        env = Env(self)
        recs = [asst("a1", T0, tools=[("g1", "Agent", {"subagent_type": "worker-sonnet", "prompt": "x"})]), result("r1", T0 + 1200, "g1")]
        _, d = env.week({"-Users-x-p/a.jsonl": recs})
        cy = M.cycle(d["gaps"], WEEK, CFG, TZ)
        self.assertEqual(cy["total_h"], 0)
        self.assertAlmostEqual(cy["waiting_on_subagent_h"] * 3600, 1200, places=3)

    def test_background_agent_gap_is_running(self):
        env = Env(self)
        recs = [asst("a1", T0, tools=[("g1", "Agent", {"subagent_type": "worker-haiku", "run_in_background": True})]), result("r1", T0 + 20, "g1")]
        _, d = env.week({"-Users-x-p/a.jsonl": recs})
        cy = M.cycle(d["gaps"], WEEK, CFG, TZ)
        self.assertAlmostEqual(cy["total_h"] * 3600, 20, places=3)

    def test_polling_gap_counted_separately(self):
        env = Env(self)
        recs = [asst("a1", T0, tools=[("p1", "Bash", {"command": "sleep 120; ls"})]), result("r1", T0 + 120, "p1")]
        _, d = env.week({"-Users-x-p/a.jsonl": recs})
        cy = M.cycle(d["gaps"], WEEK, CFG, TZ)
        self.assertAlmostEqual(cy["polling_h"] * 3600, 120, places=3)
        self.assertAlmostEqual(cy["total_h"] * 3600, 120, places=3)

    def test_copied_records_in_forked_file_count_once(self):
        env = Env(self)
        recs = [asst("a1", T0, tools=[("t1", "Read")]), result("r1", T0 + 60, "t1"), asst("a2", T0 + 90, stop="end_turn")]
        _, d = env.week({"-Users-x-p/a.jsonl": recs, "-Users-x-p/b.jsonl": recs})
        cy = M.cycle(d["gaps"], WEEK, CFG, TZ)
        self.assertAlmostEqual(cy["total_h"] * 3600, 90, places=3)


class TestProject(unittest.TestCase):
    def test_project_names(self):
        R = CFG["project_rules"]
        self.assertEqual(C.project_of("-Users-someone-code-HARBOR--claude-worktrees-x-1/a.jsonl", R), "HARBOR")
        self.assertEqual(C.project_of("-Users-someone-code-LANTERN-GIT-app/a.jsonl", R), "LANTERN")
        self.assertEqual(C.project_of("-Users-someone-code-Orchard--claude-worktrees-y/a.jsonl", R), "Orchard")
        self.assertEqual(C.project_of("-Users-someone-code-ACME-data-GIT-data-hub/a.jsonl", R), "ACME-data")
        self.assertEqual(C.project_of("-Users-someone-Library-CloudStorage-GoogleDrive-someone-gmail-com-My-Drive-HARBOR-files/a.jsonl", R), "HARBOR")
        self.assertEqual(C.project_of("-private-tmp-tmpabc-project/a.jsonl", R), "other")
        self.assertEqual(C.project_of("-Users-someone/a.jsonl", R), "other")
        self.assertEqual(C.project_of("ssh-00000000-0000-4000-8000-000000000000/a.jsonl", R), "other")

    def test_unmatched_folder_names_never_reach_output(self):
        env = Env(self)
        recs = [asst("a1", T0, mid="m1"), user("h1", T0 + 5, "hi", origin={"kind": "human"})]
        col, d = env.week({"-Users-someone-Library-CloudStorage-GoogleDrive-someone-gmail-com-X/a.jsonl": recs,
                           "-private-tmp-tmpq-project/b.jsonl": [asst("a2", T0, mid="m2")]})
        w = M.compute_week(WEEK, d, CFG, TZ, None, None)
        blob = json.dumps(w).lower()
        for banned in ("gmail", "/users" "/", "private-tmp", "someone"):
            self.assertNotIn(banned, blob)
        self.assertEqual(set(w["cycle"]["by_project"]) | set(w["hands_on"]["by_project"]), {"other"})


class TestWeeks(unittest.TestCase):
    def test_week_length_and_dst_change(self):
        self.assertEqual(W.week_hours("2026-W44", TZ), 169.0)   # contains 2026-11-01 fall-back
        self.assertEqual(W.week_hours("2026-W45", TZ), 168.0)
        self.assertEqual(W.week_hours("2026-W10", TZ), 167.0)   # 2026-03-08 spring-forward

    def test_boundaries_in_local_time(self):
        w45 = W.week_bounds("2026-W45", TZ)[0]
        self.assertEqual(w45, dt.datetime(2026, 11, 2, 6, 0, tzinfo=dt.timezone.utc).timestamp())  # Monday 00:00 CST
        last_sec_w44 = w45 - 1
        self.assertEqual(W.week_of_epoch(last_sec_w44, TZ), "2026-W44")
        self.assertEqual(W.week_of_epoch(w45, TZ), "2026-W45")
        # 01:30 CDT on the DST change Sunday, and 01:30 CST an hour later: both W44
        a = dt.datetime(2026, 11, 1, 6, 30, tzinfo=dt.timezone.utc).timestamp()
        b = dt.datetime(2026, 11, 1, 7, 30, tzinfo=dt.timezone.utc).timestamp()
        self.assertEqual(W.week_of_epoch(a, TZ), "2026-W44")
        self.assertEqual(W.week_of_epoch(b, TZ), "2026-W44")
        # a UTC-Monday event that is still local Sunday belongs to the earlier week
        ev = dt.datetime(2026, 12, 7, 4, 0, tzinfo=dt.timezone.utc).timestamp()  # Sunday 22:00 CST
        self.assertEqual(W.week_of_epoch(ev, TZ), "2026-W49")

    def test_split_by_week_uses_local_boundaries_and_dst(self):
        col = C.Collected()
        w45 = W.week_bounds("2026-W45", TZ)[0]
        col.humans[1] = (w45 - 1, "prompt", 0, 0, "p")
        col.humans[2] = (w45, "prompt", 0, 0, "p")
        res = M.split_by_week(col, ["2026-W44", "2026-W45"], TZ)
        self.assertEqual(len(res["2026-W44"]["humans"]), 1)
        self.assertEqual(len(res["2026-W45"]["humans"]), 1)

    def test_hands_on_invariant_in_dst_week(self):
        a, b = W.week_bounds("2026-W44", TZ)
        hum = [(a + i * 600, "prompt", 100, 50, "p") for i in range(int((b - a) // 600))]
        r = M.hands_on(hum, "2026-W44", CFG, TZ)
        self.assertTrue(r["invariant_ok"])
        self.assertLessEqual(r["high"], 169.0)

    def test_last_complete_week(self):
        now = dt.datetime(2026, 12, 16, 12, 0, tzinfo=TZ)
        self.assertEqual(W.last_complete_week(TZ, now), "2026-W50")
        now = dt.datetime(2026, 12, 14, 0, 0, tzinfo=TZ)  # Monday
        self.assertEqual(W.last_complete_week(TZ, now), "2026-W50")


class TestPricing(unittest.TestCase):
    def test_haiku_5_5_long_prompt_multiplier(self):
        # prompt = input + cache read + cache write
        short = M.token_cost("haiku-5-5", 50000, 1000, 50000, 0, 0, CFG)   # exactly 100,000: no multiplier
        longp = M.token_cost("haiku-5-5", 50000, 1000, 50001, 0, 0, CFG)   # 100,001: x5
        exp_short = (50000 * 0.10 + 1000 * 0.50 + 50000 * 0.01) / 1e6
        self.assertAlmostEqual(short, exp_short, places=9)
        self.assertAlmostEqual(longp, 5 * (50000 * 0.10 + 1000 * 0.50 + 50001 * 0.01) / 1e6, places=9)
        long_via_write = M.token_cost("haiku-5-5", 0, 0, 0, 100001, 0, CFG)
        self.assertAlmostEqual(long_via_write, 5 * 100001 * 0.125 / 1e6, places=9)

    def test_cache_write_and_read_prices(self):
        c = M.token_cost("sonnet-5-5", 0, 0, 1000000, 1000000, 1000000, CFG)
        self.assertAlmostEqual(c, 0.10 + 2 * 1.25 + 2 * 2.0, places=9)
        c = M.token_cost("fable-5-2", 0, 0, 1000000, 0, 0, CFG)
        self.assertAlmostEqual(c, 0.20, places=9)
        c = M.token_cost("opus-5", 0, 0, 1000000, 0, 0, CFG)
        self.assertAlmostEqual(c, 0.5, places=9)

    def test_model_name_normalisation(self):
        self.assertEqual(C.normalize_model("claude-opus-5-5[1m]"), "opus-5-5")
        self.assertEqual(C.normalize_model("claude-haiku-4-5-20251001"), "haiku-4-5")

    def test_unknown_model_gives_null_cost_and_warning(self):
        self.assertIsNone(M.token_cost("mystery-9", 1000, 1000, 0, 0, 0, CFG))
        usage = [(10, T0, "mystery-9", 100, 0, 0, 0, 0, False, "p"), (10, T0, "sonnet-5-5", 1000000, 0, 0, 0, 0, False, "p")]
        data = {"usage": usage, "tools": [], "results": [], "humans": [], "gaps": []}
        w = M.compute_week(WEEK, data, CFG, TZ, None, None)
        self.assertEqual(w["usage"]["unknown_models"], ["mystery-9"])
        self.assertTrue(any("mystery-9" in x for x in w["warnings"]))
        self.assertIsNone(w["efficiency"]["by_model"]["mystery-9"]["cost"])
        self.assertAlmostEqual(w["usage"]["list_price_cost"], 2.0001, places=6)


class TestClassifier(unittest.TestCase):
    def test_classes(self):
        k = lambda p: M.classify_path(p, CFG)
        self.assertEqual(k("src/agent/internal/check/check.go"), "code")
        self.assertEqual(k("src/agent/internal/check/check_test.go"), "test")
        self.assertEqual(k("patterns/x/tests/test_a.py"), "test")
        self.assertEqual(k("web/app.spec.ts"), "test")
        self.assertEqual(k(".github/workflows/ci.yml"), "config")
        self.assertEqual(k("platform/cloud/gcp/main.tf"), "config")
        self.assertEqual(k("scripts/run.sh"), "config")
        self.assertEqual(k("deploy/Dockerfile"), "config")
        self.assertEqual(k("com.example.x.plist"), "config")
        self.assertEqual(k("pyproject.toml"), "config")
        self.assertEqual(k("docs/plans/project-plan.md"), "docs")
        self.assertEqual(k("docs/site/index.html"), "excluded")
        self.assertEqual(k("web/index.html"), "excluded")
        cfg2 = json.loads(json.dumps(CFG))
        cfg2["file_classes"]["code_html_allow"] = ["web/"]
        self.assertEqual(M.classify_path("web/index.html", cfg2), "code")
        self.assertEqual(M.classify_path("docs/index.html", cfg2), "excluded")
        for p in ("a/run.txt", "x/example-output.txt", "x/y.log", "x/y.out", "example_module.py.txt"):
            self.assertEqual(k(p), "excluded", p)
        for p in ("repo/build-record/a.md", "spikes/s1/main.go", "x/spikes/y.py", "plans/foo-evidence/a.md", "a/artifacts/r.md",
                  "a/checkpoints/c.go", "pkg/testdata/p.plist", "pkg/legacy_golden/a.go", "w/work/a.py", "x/harvest/a.py"):
            self.assertEqual(k(p), "excluded", p)
        self.assertEqual(k("docs/a.rst"), "docs")
        self.assertEqual(CFG["words_per_doc_line"], 14.8)
        self.assertEqual(k("package-lock.json"), "excluded")
        self.assertEqual(k("go.sum"), "excluded")
        self.assertEqual(k("a/b/data.json"), "excluded")
        self.assertEqual(k("x/y.jsonl"), "excluded")
        self.assertEqual(k("x/y.csv"), "excluded")
        self.assertEqual(k("img/logo.svg"), "excluded")
        self.assertEqual(k("a/__snapshots__/x.snap"), "excluded")
        self.assertEqual(k("Foo.xcodeproj/project.pbxproj"), "excluded")
        self.assertEqual(k("DATA/evidence/run1/out.py"), "excluded")
        self.assertEqual(k("node_modules/x/index.js"), "excluded")
        self.assertEqual(k("static/app.min.js"), "excluded")
        self.assertEqual(k("vendor/lib/a.go"), "excluded")
        self.assertEqual(k("bin/blob.bin"), "other")

    def test_cap_and_excluded_counts(self):
        files = [{"path": "a.go", "additions": 4000, "deletions": 1}, {"path": "b_test.go", "additions": 10, "deletions": 0},
                 {"path": "pkg-lock.json", "additions": 999, "deletions": 0}, {"path": "docs/a.md", "additions": 100, "deletions": 5},
                 {"path": "x.bin", "additions": 7, "deletions": 0}]
        r = M.classify_pr_files(files, CFG)
        self.assertEqual(r["code"], 1500)
        self.assertEqual(r["capped_lines"], 2500)
        self.assertEqual(r["test"], 10)
        self.assertEqual(r["excluded_lines"], 999)
        self.assertEqual(r["docs"], 100)
        self.assertEqual(r["unclassified_lines"], 7)


class TestEquivalent(unittest.TestCase):
    RATES = {k: {"p25": 10.0, "p50": 20.0, "p75": 40.0, "count": 5, "title": v["title"]} for k, v in CFG["labor"].items()}

    def test_hours_and_cost_use_low_base_high_rates(self):
        drivers = {"lines_code": 2500, "lines_test": 0, "lines_config": 0, "words_docs": 0, "critic_runs": 2,
                   "research_items": 10, "sysadmin_calls": 30, "pm_items": 6}
        eq = M.equivalent(CFG, self.RATES, drivers)
        se = [r for r in eq["rows"] if r["key"] == "software_engineer"][0]
        self.assertAlmostEqual(se["hours"]["low"], 50.0)
        self.assertAlmostEqual(se["hours"]["base"], 100.0)
        self.assertAlmostEqual(se["hours"]["high"], 2500 / 12)
        self.assertAlmostEqual(se["cost"]["base"], 100.0 * 20.0)
        self.assertAlmostEqual(se["cost"]["low"], 50.0 * 10.0)
        qa = [r for r in eq["rows"] if r["key"] == "quality_assurance_engineer"][0]
        self.assertAlmostEqual(qa["hours"]["base"], 3.0)
        pm = [r for r in eq["rows"] if r["key"] == "project_manager"][0]
        self.assertAlmostEqual(pm["hours"]["base"], 1.0)
        self.assertFalse(eq["partial"])

    def test_missing_driver_is_partial_not_zero(self):
        drivers = {"lines_code": None, "lines_test": None, "lines_config": None, "words_docs": None, "critic_runs": 1,
                   "research_items": 0, "sysadmin_calls": 0, "pm_items": None}
        eq = M.equivalent(CFG, self.RATES, drivers)
        self.assertTrue(eq["partial"])
        self.assertIsNone([r for r in eq["rows"] if r["key"] == "software_engineer"][0]["hours"])


class TestRender(unittest.TestCase):
    def test_render_page_without_github_or_rates(self):
        data = {"usage": [(10, T0, "sonnet-5-5", 100, 0, 0, 0, 0, False, "p")], "tools": [], "results": [],
                "humans": [(T0, "prompt", 100, 0, "p")], "gaps": [(T0, T0 + 60, 0, "sonnet-5-5", False, "p")]}
        w = M.compute_week(WEEK, data, CFG, TZ, None, None)
        w["generated"] = "now"
        import render
        html_text = render.render_week(w, M.trend({WEEK: w}, WEEK))
        self.assertIn("not available", html_text)
        for banned in ("http://", "https://", "<script", "<link", "@import", "src="):
            self.assertNotIn(banned, html_text)
        self.assertIn("prefers-color-scheme:dark", html_text)

class TestRound2Collection(unittest.TestCase):
    def test_typing_time_limited_by_time_since_previous_human_event(self):
        hum = [(T0, "prompt", 0, 0, "p"), (T0 + 60, "prompt", 20000, 0, "p")]  # 20000 chars would be 100 min of typing
        r = M.hands_on(hum, WEEK, CFG, TZ)
        # second event can only have typed for the 60 s that passed: interval 75 s, first interval 15 s, they overlap
        self.assertAlmostEqual(r["base"] * 3600, 15 + 75 - 15, places=3)
        self.assertAlmostEqual(r["low"] * 3600, 75, places=3)
        self.assertEqual(r["typing_limited_events"], 1)
        # a different session's event counts as "previous" too (the list is global)
        self.assertAlmostEqual(r["shares"]["typing"] + r["shares"]["reading"] + r["shares"]["overhead"], 1.0, places=6)

    def test_typing_shares_reported(self):
        hum = [(T0, "prompt", 200, 238, "p")]  # 60 s typing, 60 s reading, 15 s overhead
        r = M.hands_on(hum, WEEK, CFG, TZ)
        self.assertAlmostEqual(r["shares"]["typing"], 60 / 135.0, places=6)
        self.assertAlmostEqual(r["shares"]["reading"], 60 / 135.0, places=6)

    def test_idle_after_user_record_not_credited_unless_reply_follows(self):
        env = Env(self)
        recs = [asst("a1", T0, stop="end_turn"),
                user("c1", T0 + 100, "This session is being continued from a previous", isCompactSummary=True),
                user("h1", T0 + 4000, "next prompt", origin={"kind": "human"}),   # 3900 s after the summary: idle, not credited
                asst("a2", T0 + 4030, tools=[("t1", "Read")]),                    # user -> assistant: credited (30 s)
                result("r1", T0 + 4040, "t1"),                                     # assistant -> result: credited (10 s)
                asst("a3", T0 + 4050, stop="end_turn")]                            # result -> assistant: credited (10 s)
        _, d = env.week({"-Users-x-p/a.jsonl": recs})
        cy = M.cycle(d["gaps"], WEEK, CFG, TZ)
        self.assertAlmostEqual(cy["total_h"] * 3600, 30 + 10 + 10, places=3)

    def test_meta_record_followed_by_plain_user_record_not_credited(self):
        env = Env(self)
        recs = [user("m1", T0, "meta", isMeta=True), user("h1", T0 + 500, "typed", origin={"kind": "human"}), asst("a1", T0 + 520, stop="end_turn")]
        _, d = env.week({"-Users-x-p/a.jsonl": recs})
        cy = M.cycle(d["gaps"], WEEK, CFG, TZ)
        self.assertAlmostEqual(cy["total_h"] * 3600, 20, places=3)

    def test_active_hours_exclude_polling(self):
        gaps = [(T0, T0 + 600, 0, "m", False, "p"), (T0 + 600, T0 + 1200, 1, "m", False, "p")]
        cy = M.cycle(gaps, WEEK, CFG, TZ)
        self.assertAlmostEqual(cy["total_h"], 1200 / 3600, places=6)
        self.assertAlmostEqual(cy["active_h"], 600 / 3600, places=6)

    def queued(self, uuid, ts, text, kind="human", src="x"):
        return {"type": "attachment", "uuid": uuid, "timestamp": iso(ts), "sessionId": "s",
                "attachment": {"type": "queued_command", "prompt": text, "source_uuid": src, "origin": {"kind": kind},
                               "timestamp": iso(ts)}}

    def test_queued_human_messages_counted_and_deduplicated(self):
        env = Env(self)
        recs = [asst("a0", T0 - 50, stop=None),
                self.queued("q1", T0, "only queued text"),
                self.queued("q2", T0 + 10, "also appears as a user record"),
                user("h2", T0 + 60, "also appears as a user record", origin={"kind": "human"}),
                self.queued("q3", T0 + 20, "from a task", kind="task-notification")]
        col = env.run({"-Users-x-p/a.jsonl": recs})
        kinds = sorted(v[1] for v in col.humans.values())
        self.assertEqual(kinds, ["prompt", "prompt"])  # q1 and h2; q2 is the same message as h2; q3 is not human

    def test_image_only_human_prompt_counted(self):
        env = Env(self)
        rec = {"type": "user", "uuid": "i1", "timestamp": iso(T0), "origin": {"kind": "human"},
               "message": {"role": "user", "content": [{"type": "image", "source": {"type": "base64", "data": "AAAA"}}]}}
        col = env.run({"-Users-x-p/a.jsonl": [rec]})
        self.assertEqual([(v[1], v[2]) for v in col.humans.values()], [("prompt", 0)])


class TestRound2Failures(unittest.TestCase):
    def cfg_file(self, env, **over):
        c = json.loads(json.dumps(CFG))
        c.update(over)
        p = os.path.join(env.dir, "cfg.json")
        with open(p, "w") as f:
            json.dump(c, f)
        return p

    def source(self, env, week_label):
        a, b = W.week_bounds(week_label, TZ)
        t = a + 10 * 3600
        recs = [user("h1", t, "hello there", origin={"kind": "human"}), asst("a1", t + 10, mid="m1", tools=[("t1", "Read")]),
                result("r1", t + 20, "t1"), asst("a2", t + 30, mid="m2", stop="end_turn")]
        root = os.path.join(env.dir, "src")
        d = os.path.join(root, "-Users-x-Orchard")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "s.jsonl"), "w") as f:
            for r in recs:
                f.write(json.dumps(r, separators=(",", ":")) + "\n")
        return root

    def run_main(self, argv):
        import io
        import contextlib
        import usage_report as U
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = U.main(argv)
        return code, err.getvalue()

    def test_no_transcript_files_refuses_and_keeps_stored_file(self):
        import hashlib
        env = Env(self)
        out = os.path.join(env.dir, "out")
        os.makedirs(os.path.join(out, "weeks"))
        stored = os.path.join(out, "weeks", WEEK + ".json")
        with open(stored, "w") as f:
            json.dump({"week": WEEK, "marker": "good"}, f)
        h = hashlib.sha256(open(stored, "rb").read()).hexdigest()
        empty = os.path.join(env.dir, "empty")
        os.makedirs(empty)
        cfgp = self.cfg_file(env, sources=[empty])
        code, err = self.run_main(["--config", cfgp, "--out", out, "run", "--week", WEEK, "--no-github"])
        self.assertEqual(code, 2)
        self.assertIn("REFUSED", err)
        self.assertEqual(hashlib.sha256(open(stored, "rb").read()).hexdigest(), h)
        self.assertFalse(os.path.exists(os.path.join(out, "reports", WEEK + ".html")))

    def test_files_but_no_messages_refuses(self):
        env = Env(self)
        root = os.path.join(env.dir, "src", "-Users-x-p")
        os.makedirs(root)
        with open(os.path.join(root, "s.jsonl"), "w") as f:
            f.write(json.dumps({"type": "summary", "x": 1}, separators=(",", ":")) + "\n")
        out = os.path.join(env.dir, "out")
        code, err = self.run_main(["--config", self.cfg_file(env, sources=[os.path.join(env.dir, "src")]), "--out", out, "run", "--week", WEEK, "--no-github"])
        self.assertEqual(code, 2)
        self.assertFalse(os.path.exists(os.path.join(out, "weeks")))

    def test_unreadable_file_and_bad_lines_warn_and_exit_3(self):
        env = Env(self)
        root = self.source(env, WEEK)
        d = os.path.join(root, "-Users-x-Orchard")
        with open(os.path.join(d, "bad.jsonl"), "w") as f:
            f.write('{"type":"user" broken line\n')
        locked = os.path.join(d, "locked.jsonl")
        with open(locked, "w") as f:
            f.write("{}\n")
        os.chmod(locked, 0)
        self.addCleanup(lambda: os.chmod(locked, 0o600))
        out = os.path.join(env.dir, "out")
        code, err = self.run_main(["--config", self.cfg_file(env, sources=[root]), "--out", out, "run", "--week", WEEK, "--no-github"])
        self.assertEqual(code, 3)
        w = json.load(open(os.path.join(out, "weeks", WEEK + ".json")))
        self.assertEqual(w["files_unreadable"], 1)
        self.assertEqual(w["bad_lines"], 1)
        self.assertEqual(w["files_scanned"], 3)
        page = open(os.path.join(out, "reports", WEEK + ".html")).read()
        self.assertIn("could not be read", page)
        self.assertIn("could not be parsed", page)

    def test_clean_run_exits_0(self):
        env = Env(self)
        root = self.source(env, WEEK)
        out = os.path.join(env.dir, "out")
        code, _ = self.run_main(["--config", self.cfg_file(env, sources=[root]), "--out", out, "run", "--week", WEEK, "--no-github"])
        self.assertEqual(code, 0)

    def test_history_file_of_another_version_never_stops_the_weekly_run(self):
        """H3, full run path: a history-data.json written by another version must not stop `run`, `render` or the exports."""
        env = Env(self)
        root = self.source(env, WEEK)
        out = os.path.join(env.dir, "out")
        cfg_path = self.cfg_file(env, sources=[root])
        code, _ = self.run_main(["--config", cfg_path, "--out", out, "run", "--week", WEEK, "--no-github"])
        self.assertEqual(code, 0)
        hist = os.path.join(out, "history")
        os.makedirs(hist, exist_ok=True)
        with open(os.path.join(hist, "history-data.json"), "w") as f:
            json.dump({"monthly": [{"month": "2021-11"}], "yearly": [], "about": {}}, f)  # a file from an older version: no schema field
        for argv in (["run", "--week", WEEK, "--no-github"], ["render", "--week", WEEK]):
            code, err = self.run_main(["--config", cfg_path, "--out", out] + argv)
            self.assertEqual(code, 0, (argv, err))
            with open(os.path.join(out, "reports", WEEK + ".html")) as f:
                page = f.read()
            self.assertIn("could not be shown", page)
            self.assertIn("<h2>", page)
            self.assertTrue(os.path.exists(os.path.join(out, "usage-data.json")))
        # an exception inside the history code itself is a warning and a one-line note, not a failed run
        import render_history as RH
        orig = RH.section
        RH.section = lambda *a, **k: (_ for _ in ()).throw(KeyError("commits_ai_builder_bots"))
        try:
            with open(os.path.join(hist, "history-data.json"), "w") as f:
                json.dump({"schema": 3, "monthly": [{"month": "2021-11"}], "yearly": [], "about": {}}, f)
            code, err = self.run_main(["--config", cfg_path, "--out", out, "render", "--week", WEEK])
        finally:
            RH.section = orig
        self.assertEqual(code, 0)
        self.assertIn("could not be shown", err)

    def test_gh_missing_keeps_cached_data_marked_stale(self):
        import datetime as _dt
        import github as G
        import usage_report as U
        env = Env(self)
        out = os.path.join(env.dir, "out")
        raw = {"prs": [{"id": "1", "number": 7, "title": "feat: x", "repo": "o/r", "createdAt": "2026-12-07T10:00:00Z",
                        "mergedAt": "2026-12-07T11:00:00Z", "additions": 5, "deletions": 0, "files": [{"path": "a.go", "additions": 5, "deletions": 0}]}],
               "created": 1, "closed_unmerged": 0, "notes": [], "fetched": "2026-12-08"}
        U.save_json(G.cache_path(out, WEEK), raw)
        cfg = json.loads(json.dumps(CFG))
        cfg["gh_path"] = []
        now = _dt.datetime(2026, 12, 15, 12, 0, tzinfo=TZ)  # 1 day after the week: cache is not yet trusted, refresh is tried
        import unittest.mock as mock
        with mock.patch.dict(os.environ, {"PATH": env.dir}):
            gh, info = U.get_github(WEEK, cfg, TZ, out, True, now=now)
        self.assertEqual(info["error"], "missing")
        self.assertEqual(info["source"], "stale")
        self.assertTrue(gh["stale"])
        self.assertEqual(gh["stale_since"], "2026-12-08")
        self.assertEqual(len(gh["prs"]), 1)

    def test_gh_missing_without_cache_and_stored_github_keeps_stored_file(self):
        import usage_report as U
        import unittest.mock as mock
        env = Env(self)
        out = os.path.join(env.dir, "out")
        U.save_json(U.week_path(out, WEEK), {"week": WEEK, "github": {"merged": 3}})
        cfg = json.loads(json.dumps(CFG))
        cfg["gh_path"] = []
        with mock.patch.dict(os.environ, {"PATH": env.dir}):
            gh, info = U.get_github(WEEK, cfg, TZ, out, True)
        self.assertIsNone(gh)
        self.assertTrue(info["keep_stored"])

    def test_old_week_uses_cache_without_calling_gh(self):
        import datetime as _dt
        import github as G
        import usage_report as U
        env = Env(self)
        out = os.path.join(env.dir, "out")
        U.save_json(G.cache_path(out, WEEK), {"prs": [], "created": 0, "closed_unmerged": 0, "notes": [], "fetched": "2026-12-08"})
        now = _dt.datetime(2027, 1, 20, tzinfo=TZ)
        gh, info = U.get_github(WEEK, CFG, TZ, out, True, now=now)
        self.assertEqual(info["source"], "cache")
        self.assertIsNone(info["error"])

    def test_gh_retries_three_times_then_succeeds(self):
        import github as G

        class P:
            def __init__(self, rc, out="", err=""):
                self.returncode, self.stdout, self.stderr = rc, out, err
        calls = []

        def runner(cmd):
            calls.append(1)
            if len(calls) < 3:
                return P(1, "", "connection reset by peer")
            return P(0, json.dumps({"data": {"ok": 1}}))
        sleeps = []
        self.assertEqual(G.gh_graphql("q", {}, runner=runner, retries=3, backoff=(2, 6), sleep=sleeps.append), {"ok": 1})
        self.assertEqual(len(calls), 3)
        self.assertEqual(sleeps, [2, 6])

        def always(cmd):
            return P(1, "", "HTTP 401 Bad credentials")
        with self.assertRaises(G.GhError) as cm:
            G.gh_graphql("q", {}, runner=always, retries=3, sleep=lambda s: None)
        self.assertEqual(cm.exception.category, "auth")

    def test_error_categories(self):
        import github as G
        self.assertEqual(G.categorize("API rate limit exceeded"), "rate limit")
        self.assertEqual(G.categorize("dial tcp: lookup api.github.com: no such host / connection refused"), "network")
        self.assertEqual(G.categorize("gh auth login required"), "auth")
        self.assertEqual(G.categorize("weird"), "other")

    def test_resolve_gh_prefers_config_candidates(self):
        import github as G
        env = Env(self)
        fake = os.path.join(env.dir, "gh")
        open(fake, "w").write("#!/bin/sh\n")
        os.chmod(fake, 0o755)
        self.assertEqual(G.resolve_gh({"gh_path": ["/nonexistent/gh", fake]}), fake)

    def test_atomic_write_leaves_old_file_when_write_fails(self):
        import usage_report as U
        env = Env(self)
        p = os.path.join(env.dir, "x.json")
        U.atomic_write(p, "good")

        class Boom:
            def __str__(self):
                raise RuntimeError("killed")
        with self.assertRaises(Exception):
            U.save_json(p, {"a": Boom()})
        self.assertEqual(open(p).read(), "good")
        self.assertEqual([f for f in os.listdir(env.dir) if "tmp" in f], [])

    def test_target_with_no_data_reads_no_data_not_met(self):
        import render
        cell = render.target_cell(None, False, "under 115 a week")
        self.assertIn("no data", cell)
        self.assertNotIn("met</td>", cell.replace("not met", ""))
        data = {"usage": [(10, T0, "sonnet-5-5", 100, 0, 0, 0, 0, False, "p")], "tools": [], "results": [], "humans": [], "gaps": []}
        w = M.compute_week(WEEK, data, CFG, TZ, None, None)
        self.assertIsNone(w["efficiency"]["polling_calls"])
        w["generated"] = "now"
        page = render.render_week(w, M.trend({WEEK: w}, WEEK))
        self.assertNotIn(">met<", page)


class TestRound2Weeks(unittest.TestCase):
    def test_run_default_fills_missing_weeks_in_last_four(self):
        import datetime as _dt
        import usage_report as U
        env = Env(self)
        out = os.path.join(env.dir, "out")
        now = _dt.datetime(2026, 12, 16, 12, 0, tzinfo=TZ)
        self.assertEqual(U.weeks_to_run(out, TZ, now), ["2026-W47", "2026-W48", "2026-W49", "2026-W50"])
        for wk in ("2026-W47", "2026-W49"):
            U.save_json(U.week_path(out, wk), {"week": wk})
        self.assertEqual(U.weeks_to_run(out, TZ, now), ["2026-W48", "2026-W50"])  # W49 stored; W50 always rebuilt
        U.save_json(U.week_path(out, "2026-W50"), {"week": "2026-W50"})
        U.save_json(U.week_path(out, "2026-W48"), {"week": "2026-W48"})
        self.assertEqual(U.weeks_to_run(out, TZ, now), ["2026-W50"])

    def test_nothing_before_week_one_and_an_empty_earlier_week_is_normal(self):
        import contextlib
        import datetime as _dt
        import io
        import usage_report as U
        env = Env(self)
        out = os.path.join(env.dir, "out")
        now = _dt.datetime(2026, 12, 16, 12, 0, tzinfo=TZ)
        self.assertEqual(U.weeks_to_run(out, TZ, now, first_week="2026-W49"), ["2026-W49", "2026-W50"])
        cfg = os.path.join(env.dir, "c.json")
        with open(cfg, "w") as f:
            json.dump(dict(CFG, week_numbering={"first_week": "2026-W49"}, sources=[env.dir]), f)
        for args in (["run", "--week", "2026-W40"], ["backfill", "--to", "2026-W40"], ["backfill", "--from", "2026-W40"], ["render", "--week", "2026-W40"]):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(U.main(["--config", cfg, "--out", out] + args + (["--no-github"] if args[0] != "render" else [])), 2)
            self.assertIn("week 1", err.getvalue())
        U.save_json(U.week_path(out, "2026-W40"), {"week": "2026-W40"})
        self.assertEqual(U.load_weeks(out), {})  # kept on disk, not used
        U._FIRST_WEEK[0] = None
        os.remove(U.week_path(out, "2026-W40"))
        self.assertEqual(os.stat(out).st_mode & 0o777, 0o700)
        root = os.path.join(env.dir, "src", "p")
        os.makedirs(root)
        t = W.week_bounds("2026-W50", TZ)[0] + 36000
        with open(os.path.join(root, "s.jsonl"), "w") as f:
            f.write("[" * 100000 + "\n")  # a damaged line is counted, not fatal
            for r in (asst("a", t, mid="m", stop="end_turn"), user("h", t + 10, "hi", origin={"kind": "human"})):
                f.write(json.dumps(r, separators=(",", ":")) + "\n")
        c = dict(CFG, sources=[os.path.join(env.dir, "src")])
        self.assertEqual(U.build_weeks(["2026-W49", "2026-W50"], c, out, use_github=False, progress=False)[0::2], (["2026-W50"], 0))

    def test_default_run_collects_once_for_non_contiguous_weeks(self):
        env = Env(self)
        root = os.path.join(env.dir, "src", "-Users-x-Orchard")
        os.makedirs(root)
        recs = []
        for i, wk in enumerate(("2026-W48", "2026-W50")):
            t = W.week_bounds(wk, TZ)[0] + 36000
            recs += [asst("a%d" % i, t, mid="m%d" % i, stop="end_turn"), user("h%d" % i, t + 10, "hi", origin={"kind": "human"})]
        with open(os.path.join(root, "s.jsonl"), "w") as f:
            for r in recs:
                f.write(json.dumps(r, separators=(",", ":")) + "\n")
        import usage_report as U
        c = json.loads(json.dumps(CFG))
        c["sources"] = [os.path.join(env.dir, "src")]
        out = os.path.join(env.dir, "out")
        done, paths, status = U.build_weeks(["2026-W48", "2026-W50"], c, out, use_github=False, progress=False)
        self.assertEqual(done, ["2026-W48", "2026-W50"])
        self.assertEqual(status, 0)


class TestRound2Equivalent(unittest.TestCase):
    def test_top_prs_and_floor_row(self):
        gh = {"prs": [
            {"number": 1, "title": "big", "repo": "o/a", "createdAt": None, "mergedAt": None, "additions": 2500, "deletions": 0,
             "files": [{"path": "a.go", "additions": 1000, "deletions": 0}]},
            {"number": 2, "title": "small", "repo": "o/a", "createdAt": None, "mergedAt": None, "additions": 50, "deletions": 0,
             "files": [{"path": "b.go", "additions": 50, "deletions": 0}, {"path": "run.txt", "additions": 9999, "deletions": 0}]}],
            "created": 2, "closed_unmerged": 0, "notes": [], "fetched": "2026-12-16"}
        rates = {k: {"p25": 10.0, "p50": 20.0, "p75": 40.0, "count": 5, "title": v["title"]} for k, v in CFG["labor"].items()}
        data = {"usage": [(10, T0, "sonnet-5-5", 100, 0, 0, 0, 0, False, "p")], "tools": [], "results": [], "humans": [],
                "gaps": [(T0, T0 + 600, 0, "sonnet-5-5", False, "p"), (T0 + 600, T0 + 1200, 1, "sonnet-5-5", False, "p")]}
        w = M.compute_week(WEEK, data, CFG, TZ, rates, gh)
        top = w["github"]["top_prs"]
        self.assertEqual([t["number"] for t in top], [1, 2])
        self.assertAlmostEqual(top[0]["hours"], 1000 / 25.0)
        self.assertAlmostEqual(top[0]["share_of_line_hours"], 40.0 / 42.0, places=6)
        self.assertEqual(w["github"]["excluded_lines"], 9999)
        fl = w["equivalent"]["floor"]
        self.assertAlmostEqual(fl["hours"], 600 / 3600, places=6)
        self.assertAlmostEqual(fl["rate"], 20.0, places=6)
        self.assertAlmostEqual(fl["cost"], 20.0 * 600 / 3600, places=6)
        import render
        w["generated"] = "now"
        page = render.render_week(w, M.trend({WEEK: w}, WEEK))
        self.assertIn("five pull requests with the most credited hours", page)
        self.assertIn("Floor", page)
        self.assertIn("estimate at assumed work rates", page.lower())
        self.assertIn("of which waiting or polling", page)

    def test_sig2(self):
        import render
        self.assertEqual(render.sig2(4519.5), "4,500")
        self.assertEqual(render.sig2(497627), "500,000")
        self.assertEqual(render.sig2(13.14), "13")
        self.assertEqual(render.sig2(0.41), "0.41")
        self.assertEqual(render.rng2(2259.7, 9088.9), "2,300 to 9,100")


class TestPrivacy(unittest.TestCase):
    def test_scrub_removes_addresses_and_at_domain(self):
        import github as G
        self.assertEqual(G.scrub("contact support" "@example.com now"), "contact [email] now")
        self.assertEqual(G.scrub_path("icons/AppIcon-512" "@2x.png"), "icons/AppIcon-512(at)2x.png")
        self.assertEqual(G.scrub_path("units/worker" "@host-1.service.d/o.conf"), "units/worker(at)host-1.service.d/o.conf")
        self.assertEqual(G.scrub("@types/node bump"), "@types/node bump")

    def test_cache_is_scrubbed_and_summary_titles_clean(self):
        import github as G
        import usage_report as U
        env = Env(self)
        out = os.path.join(env.dir, "out")
        raw = {"prs": [{"number": 1, "title": "mail noreply" "@corp.example", "repo": "o/r", "createdAt": None, "mergedAt": None,
                        "additions": 1, "deletions": 0, "files": [{"path": "a" "@b.example.txt", "additions": 1, "deletions": 0}]}],
               "created": 1, "closed_unmerged": 0, "fetched": "2026-12-16"}
        U.save_json(G.cache_path(out, WEEK), raw)
        got = G.load_cache(out, WEEK)
        s = M.github_summary(got, CFG)
        blob = json.dumps(s) + json.dumps(got)
        self.assertNotIn("@corp", blob)
        self.assertNotIn("@b.example", blob)

    def test_privacy_scan_finds_and_passes(self):
        import usage_report as U
        env = Env(self)
        out = os.path.join(env.dir, "out")
        U.save_json(os.path.join(out, "weeks", "a.json"), {"p": "clean"})
        self.assertEqual(U.privacy_scan(out), [])
        for bad in ("someone-gmail-com", "x" "@corp.example", "/Users" "/someone/x", "-private-tmp-abc"):
            U.save_json(os.path.join(out, "weeks", "b.json"), {"p": bad})
            self.assertEqual(len(U.privacy_scan(out)), 1, bad)
        os.remove(os.path.join(out, "weeks", "b.json"))
        with open(os.path.join(out, "r.html"), "w") as f:
            f.write("<p>support" "@corp.example</p>")
        self.assertEqual(len(U.privacy_scan(out)), 1)


if __name__ == "__main__":
    unittest.main()
