"""The generic settings plus the private ones: how they are merged, and that the generic file and the scripts name nobody."""
import json
import os
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import public_page as PP  # noqa: E402
import settings as ST  # noqa: E402

PRIVATE = ("config.private.json", "labels.json", "README.md", "RUNBOOK.md")  # kept out of the release, with data/ and schedule/


class TestSettings(unittest.TestCase):
    def test_merge(self):
        base = {"a": {"x": 1, "y": [1, 2]}, "b": 3}
        self.assertEqual(ST.merge(base, {"a": {"y": [9]}, "c": 4}), {"a": {"x": 1, "y": [9]}, "b": 3, "c": 4})
        self.assertEqual(base, {"a": {"x": 1, "y": [1, 2]}, "b": 3})

    def test_a_named_file_is_used_alone_and_a_missing_local_file_is_fine(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "c.json")
            with open(p, "w") as f:
                json.dump({"only": 1}, f)
            self.assertEqual(ST.load(p), {"only": 1, "sources": [os.path.join("~", ".claude", "projects")]})
            self.assertEqual(ST.load(local=os.path.join(t, "none.json")), ST.load(local=None))
            self.assertEqual(ST.load(local=p)["only"], 1)

    @unittest.skipUnless(os.path.exists(ST.OWN) and os.path.exists(PP.LABELS) and ST.load()["code_repos"]["extra"], "no private settings here")
    def test_no_released_file_holds_a_private_name(self):
        cfg, lab = ST.load(), PP.load_labels()
        words = set(PP.private_words(cfg)) | set(lab["projects"]) | set(lab["phrases"])
        for full in lab["repositories"]:
            words |= {full, full.split("/")[1]}
        rx = re.compile("|".join(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(w) for w in sorted(words, key=len, reverse=True)), re.I)
        self.assertTrue(rx.search("see %s now" % cfg["code_repos"]["extra"][0]))  # the check can fail
        self.assertTrue(rx.search("-Users-x-%s-y" % cfg["project_rules"][0]["name"]))  # also after a hyphen
        n = 0
        for dp, dn, fn in os.walk(HERE):
            dn[:] = [d for d in dn if d not in ("data", "schedule", "__pycache__")]
            for f in fn:
                if f in PRIVATE and dp == HERE:
                    continue
                with open(os.path.join(dp, f), encoding="utf-8") as h:
                    m = rx.search(h.read())
                self.assertIsNone(m, "%s holds %s" % (f, m and m.group(0)))
                n += 1
        self.assertGreater(n, 30)


if __name__ == "__main__":
    unittest.main()
