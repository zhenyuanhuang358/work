#!/usr/bin/env python3
"""json.load(open(...)) must be load_json() from tools/json_load.py."""
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import json_load  # noqa: E402
import open_json_check as check  # noqa: E402

OLD = "data = json.load(open(path))\n"


class OpenJsonCheck(unittest.TestCase):
    def test_old_pattern_names_the_fix(self):
        bad = check.scan_text("tools/example.py", OLD)
        self.assertEqual(len(bad), 1)
        self.assertIn("load_json() from tools/json_load.py", bad[0][1])

    def test_load_json_call_is_clean(self):
        self.assertEqual(check.scan_text("tools/example.py", "data = load_json(path)\n"), [])

    def test_owned_file_cannot_grow(self):
        text = "json.load(open(p))\njson.load(open(q))\n"
        bad = check.scan_text("tools/scan.py", text)
        self.assertTrue(bad)
        self.assertIn("load_json() from tools/json_load.py", bad[0][1])

    def test_repo_is_within_the_cap(self):
        self.assertEqual(check.scan(REPO), [])


class LoadJson(unittest.TestCase):
    def test_reads_and_closes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "sample.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write('{"name": "中文"}\n')
            self.assertEqual(json_load.load_json(path)["name"], "中文")
            # A second open must succeed. A leaked handle would still allow this
            # on CPython, so the checker above is what rejects the old call.
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(handle.read().strip(), '{"name": "中文"}')


if __name__ == "__main__":
    unittest.main()
