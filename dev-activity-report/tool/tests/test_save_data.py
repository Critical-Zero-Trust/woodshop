import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import save_data as SD  # noqa: E402
import usage_report as U  # noqa: E402


def git(cwd, *a):
    return subprocess.run(["git", "-C", cwd, "-c", "user.name=t", "-c", "user.email=t" "@example.invalid"] + list(a),
                          check=True, capture_output=True, text=True).stdout.strip()


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = os.path.realpath(t.name)
        self.out, self.dest = os.path.join(self.dir, "out"), os.path.join(self.dir, "dest")
        self.put("weeks/2026-W50.json", {"week": "2026-W50"})
        self.put("history/raw/billing/premium-2025-07.json", {"body": 1})
        self.put("history/private/vscode/x/chat.json", {"prompt": "SECRET PROMPT"})
        self.put("repos/r/data.json", {"a": 1})
        self.put("other.json", {"a": 1})

    def put(self, rel, obj, root=None):
        p = os.path.join(root or self.out, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(obj if isinstance(obj, str) else json.dumps(obj))

    def copy(self):
        return SD.copy(self.out, self.dest, U.PRIVACY_PATTERNS, U.atomic_write)

    def files(self, root=None):
        root = root or self.dest
        return sorted(os.path.relpath(os.path.join(d, f), root) for d, _, fs in os.walk(root) for f in fs)


class TestCopy(Base):
    def test_only_listed_files_are_copied(self):
        self.assertEqual(len(self.copy()[0]), 2)
        self.assertEqual(self.files(), ["history/raw/billing/premium-2025-07.json", "weeks/2026-W50.json"])
        self.assertEqual(self.copy()[:2], ([], 2))

    def test_private_content_stops_everything(self):
        for bad in ("/Users" "/someone/x", "x" "@corp.example", "ghp_" + "a" * 36, "sk-" + "b" * 30):
            self.put("weeks/2026-W51.json", {"p": bad})
            with self.assertRaises(SD.SaveError):
                self.copy()
            self.assertEqual(self.files(), [], bad)

    def test_file_names_that_only_look_like_keys_pass(self):
        self.put("github/2026-W50.json", {"path": "docs/task-list-for-the-example-project.md"})
        self.assertEqual(len(self.copy()[0]), 3)

    def test_symbolic_links_are_refused(self):
        os.symlink(os.path.join(self.out, "history/private/vscode/x/chat.json"), os.path.join(self.out, "weeks/2026-W49.json"))
        with self.assertRaises(SD.SaveError):
            self.copy()
        os.remove(os.path.join(self.out, "weeks/2026-W49.json"))
        os.symlink(os.path.join(self.out, "history/private/vscode/x"), os.path.join(self.out, "issues"))
        with self.assertRaises(SD.SaveError):
            self.copy()
        self.assertEqual(self.files(), [])

    def test_saved_copy_survives_missing_broken_and_shrunken_sources(self):
        big = {"week": "2026-W50", "rows": list(range(100))}
        self.put("weeks/2026-W50.json", big)
        self.copy()
        self.put("weeks/2026-W50.json", {"week": "2026-W50"})
        self.put("history/raw/billing/premium-2025-07.json", "{broken")
        written, _, warns = self.copy()
        self.assertEqual((written, len(warns)), ([], 2))
        with open(os.path.join(self.dest, "weeks/2026-W50.json")) as f:
            self.assertEqual(json.load(f), big)
        os.remove(os.path.join(self.out, "history/raw/billing/premium-2025-07.json"))
        self.copy()
        self.assertIn("history/raw/billing/premium-2025-07.json", self.files())

    def test_empty_output_is_refused(self):
        os.remove(os.path.join(self.out, "weeks/2026-W50.json"))
        self.assertEqual(U.main(["--out", self.out, "save-data", "--dest", self.dest]), U.EXIT_REFUSED)


class TestPullRequest(Base):
    def setUp(self):
        super().setUp()
        self.origin, self.checkout = os.path.join(self.dir, "origin.git"), os.path.join(self.dir, "co")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.origin], check=True)
        subprocess.run(["git", "clone", "-q", self.origin, self.checkout], check=True, capture_output=True)
        git(self.checkout, "commit", "-q", "--allow-empty", "-m", "first")
        git(self.checkout, "push", "-q", "origin", "HEAD:main")
        self.gh, self.fail, self.visibility = [], None, "PRIVATE"

    def run_cmd(self, cmd, cwd=None):
        if cmd[:3] == ["gh", "repo", "view"]:
            return self.visibility
        if cmd[0] == "gh":
            self.gh.append(cmd)
            if self.fail and self.fail in cmd:
                raise SD.SaveError("gh said no")
            return "https://example.invalid/pull/1"
        if "commit" in cmd:
            cmd = cmd[:1] + ["-c", "user.name=t", "-c", "user.email=t" "@example.invalid"] + cmd[1:]
        return SD._run(cmd, cwd)

    def save(self, auto_merge=True):
        return SD.save_by_pull_request(self.out, self.checkout, U.PRIVACY_PATTERNS, U.atomic_write, run=self.run_cmd, auto_merge=auto_merge)

    def assert_clean(self):
        self.assertEqual(len(git(self.checkout, "worktree", "list").splitlines()), 1)
        self.assertEqual(git(self.checkout, "branch", "--list", SD.BRANCH_PREFIX + "*"), "")
        self.assertEqual(git(self.checkout, "status", "--porcelain"), "")

    def test_branch_holds_only_data_and_main_is_untouched(self):
        main = git(self.origin, "rev-parse", "main")
        url, written, warns = self.save()
        self.assertEqual((url, len(written), warns), ("https://example.invalid/pull/1", 2, []))
        br = [b.strip("* ") for b in git(self.origin, "branch").splitlines() if SD.BRANCH_PREFIX in b]
        self.assertEqual(len(br), 1)
        names = git(self.origin, "diff", "--name-only", "main", br[0]).splitlines()
        self.assertTrue(names and all(n.startswith(SD.DATA_DIR + "/") for n in names))
        self.assertEqual(git(self.origin, "rev-parse", "main"), main)
        self.assertIn("--auto", self.gh[1])
        self.assert_clean()

    def test_only_a_private_repository_gets_the_data(self):
        for v in ("PUBLIC", "INTERNAL", ""):
            self.visibility = v
            with self.assertRaises(SD.SaveError):
                self.save()
        self.assertEqual(self.gh, [])
        self.assertEqual([b.strip("* ") for b in git(self.origin, "branch").splitlines()], ["main"])
        self.assert_clean()

    def test_two_push_addresses_are_refused(self):
        for u in (self.origin, self.origin + "2"):
            git(self.checkout, "remote", "set-url", "--add", "--push", "origin", u)
        with self.assertRaises(SD.SaveError):
            self.save()
        self.assertEqual(self.gh, [])

    def test_no_automatic_merge_unless_asked_for(self):
        self.assertEqual(self.save(auto_merge=False)[2], [])
        self.assertEqual([c[2] for c in self.gh], ["create"])

    def test_nothing_changed_opens_nothing(self):
        self.save()
        br = [b.strip("* ") for b in git(self.origin, "branch").splitlines() if SD.BRANCH_PREFIX in b][0]
        git(self.origin, "update-ref", "refs/heads/main", br)
        self.gh.clear()
        self.assertEqual(self.save()[0], None)
        self.assertEqual(self.gh, [])
        self.assert_clean()

    def test_failures_leave_nothing_behind(self):
        self.fail = "--auto"
        url, _, warns = self.save()
        self.assertTrue(url and len(warns) == 1)
        self.assert_clean()
        self.fail = "create"
        with self.assertRaises(SD.SaveError):
            self.save()
        self.assert_clean()


if __name__ == "__main__":
    unittest.main()
