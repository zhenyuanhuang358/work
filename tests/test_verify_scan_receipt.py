#!/usr/bin/env python3
"""Verification receipts must not store a local absolute path.

The old writer used os.path.abspath for scan_path and report_path. A receipt
copied off this machine then pointed at a directory that does not exist.
"""
import json
import os
import sys
import tempfile
import unittest

TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")
sys.path.insert(0, TOOLS)

import options_state as state  # noqa: E402
import verify_scan  # noqa: E402

OLD_RECEIPT = {
    "schema_version": 1,
    "run_id": "run-001",
    "scan_path": "/opt/example/run.json",
    "report_path": "/opt/example/run.md",
    "report_sha256": "abc",
    "verification_passed": True,
}


def _write_run(directory):
    scan = os.path.join(directory, "run.json")
    report = os.path.join(directory, "run.md")
    payload = {
        "id": "run-001",
        "run_id": "run-001",
        "asof": "2026-11-28T00:00:00+00:00",
        "can_open": False,
        "why_not": "休市",
        "sides": {"P": {"ok": []}, "C": {"ok": []}},
        "freshness": {"ok": True},
        "macro_today": [],
    }
    with open(scan, "w", encoding="utf-8") as file:
        json.dump(payload, file)
    with open(report, "w", encoding="utf-8") as file:
        file.write(
            "结论：不开\n## 今日消息面\n## 当前持仓\n## 公司关键数据发布\n"
            "## 候选\n## 平台核实\nrun-001 2026-11-28T00:00:00+00:00\n"
        )
    return scan, report


class VerifyScanReceipt(unittest.TestCase):
    def test_old_absolute_receipt_is_rejected(self):
        found = state.absolute_path_fields(OLD_RECEIPT)
        self.assertEqual(found, ["receipt.scan_path", "receipt.report_path"])
        self.assertIn("receipt_path()", state.ABSOLUTE_PATH_MESSAGE)
        self.assertNotIn("/opt/example/run.json", state.ABSOLUTE_PATH_MESSAGE)
        self.assertNotIn("/opt/example/run.json", " ".join(found))
        self.assertEqual(
            state.absolute_path_fields({"scan_path": r"C:\Users\example\run.json"}),
            ["receipt.scan_path"],
        )

    def test_outside_repo_keeps_only_the_file_name(self):
        self.assertEqual(state.receipt_path("/opt/example/run.json"), "run.json")
        self.assertEqual(state.receipt_path(r"C:\Users\example\run.json"), "run.json")

    def test_inside_repo_stays_relative(self):
        path = os.path.join(state.REPO, "memory", "state", "scans", "run.json")
        self.assertEqual(
            state.receipt_path(path),
            os.path.join("memory", "state", "scans", "run.json").replace("\\", "/"),
        )

    def test_verify_writes_relative_receipt_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            scan, report = _write_run(directory)
            self.assertEqual(verify_scan.run(report, scan), 0)
            with open(report + ".receipt.json", encoding="utf-8") as file:
                receipt = json.load(file)
        self.assertEqual(state.absolute_path_fields(receipt), [])
        self.assertEqual(receipt["scan_path"], "run.json")
        self.assertEqual(receipt["report_path"], "run.md")
        self.assertFalse(os.path.isabs(receipt["scan_path"]))
        self.assertFalse(os.path.isabs(receipt["report_path"]))

    def test_manifest_artifacts_are_not_absolute(self):
        with tempfile.TemporaryDirectory() as directory:
            scan, report = _write_run(directory)
            manifest = os.path.join(directory, "run.manifest.json")
            state.create_or_load_manifest(manifest, "run-001", asof="2026-11-28T00:00:00+00:00")
            state.transition(manifest, "ANALYZING")
            state.transition(manifest, "DRAFTED")
            with open(scan, encoding="utf-8") as file:
                payload = json.load(file)
            payload["run_manifest"] = manifest
            with open(scan, "w", encoding="utf-8") as file:
                json.dump(payload, file)
            self.assertEqual(verify_scan.run(report, scan), 0)
            recorded = state.read_json(manifest)
        self.assertEqual(state.absolute_path_fields(recorded.get("artifacts") or {}), [])
        self.assertEqual(recorded["artifacts"]["scan"]["path"], "run.json")
        self.assertEqual(recorded["artifacts"]["report"]["path"], "run.md")


if __name__ == "__main__":
    unittest.main()
