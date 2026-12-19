#!/usr/bin/env python3
"""A run record's 状态： line counts even when it is a bullet."""
import os
import re
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import self_check  # noqa: E402

CLOSED = ("完成", "放弃")


class RunRecordState(unittest.TestCase):
    def test_old_line_anchor_misses_a_bullet(self):
        text = "- 状态：扫描完成。\n"
        self.assertIsNone(re.search(r"^状态：\s*(\S+)", text, re.M))
        self.assertEqual(self_check.run_record_state(text), "扫描完成")

    def test_closed_tokens_stay_exact(self):
        self.assertEqual(self_check.run_record_state("状态：完成\n"), "完成")
        self.assertEqual(self_check.run_record_state("- 状态：完成\n"), "完成")
        self.assertEqual(self_check.run_record_state("- 状态：放弃。\n"), "放弃")
        self.assertEqual(self_check.run_record_state("- 状态：未完成\n"), "未完成")
        self.assertNotIn("未完成", CLOSED)

    def test_missing_status_is_named(self):
        self.assertEqual(self_check.run_record_state("没有状态行\n"), "未写状态")

    def test_open_records_are_read_and_stay_open(self):
        names = (
            "2026-11-12_options_daily.md",
            "2026-11-18_options_intraday_1052ET.md",
        )
        for name in names:
            path = os.path.join(REPO, "memory", "state", "runs", name)
            with open(path, encoding="utf-8") as handle:
                state = self_check.run_record_state(handle.read())
            self.assertNotEqual(state, "未写状态", name)
            self.assertNotIn(state, CLOSED, name)


if __name__ == "__main__":
    unittest.main()
