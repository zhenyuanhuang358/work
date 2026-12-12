#!/usr/bin/env python3
"""把已验证的期权扫描报告登记为已交付，并生成可复查的机器回执。"""

from __future__ import annotations

import argparse
import json
import os
import re

import options_state as state

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ABSOLUTE_PATH_MESSAGE = "delivery receipt stores a local absolute path. Use receipt_path()."
_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")


def _basename(path: str) -> str:
    return os.path.basename(path.replace("\\", "/"))


def is_local_absolute(value: str) -> bool:
    return os.path.isabs(value) or value.startswith("\\\\") or _DRIVE.match(value) is not None


def receipt_path(path: str, root: str | None = None) -> str:
    """Store a repo-relative path, or only the file name when the file is outside the repo."""
    text = os.fspath(path)
    if text.startswith("\\\\") or _DRIVE.match(text):
        return _basename(text)
    root = os.path.abspath(root or REPO)
    absolute = os.path.abspath(text)
    relative = os.path.relpath(absolute, root)
    if relative.startswith("..") or os.path.isabs(relative):
        return _basename(absolute)
    return relative.replace("\\", "/")


def absolute_path_fields(value, where: str = "receipt") -> list[str]:
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            found.extend(absolute_path_fields(item, f"{where}.{key}"))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found.extend(absolute_path_fields(item, f"{where}[{index}]"))
    elif isinstance(value, str) and is_local_absolute(value):
        found.append(where)
    return found


def deliver(manifest_path: str, scan_path: str, report_path: str,
            verification_receipt_path: str, output_path: str | None = None) -> dict:
    manifest = state.read_json(manifest_path)
    scan = state.read_json(scan_path)
    verification_receipt = state.read_json(verification_receipt_path)
    if not manifest or not scan or not verification_receipt:
        raise FileNotFoundError("交付所需的 manifest、scan 或验证回执不存在")
    if manifest.get("stage") not in {"VERIFIED", "DELIVERED"}:
        raise ValueError(f"只有 VERIFIED 运行才能交付，当前为 {manifest.get('stage')}")

    run_id = manifest.get("run_id")
    observed_ids = {
        manifest.get("run_id"),
        scan.get("run_id") or scan.get("id"),
        verification_receipt.get("run_id"),
    }
    if observed_ids != {run_id}:
        raise ValueError(f"交付文件运行编号不一致：{sorted(str(x) for x in observed_ids)}")
    if not os.path.exists(report_path):
        raise FileNotFoundError(report_path)

    report_sha = state.sha256_file(report_path)
    expected_report_sha = (scan.get("verification") or {}).get("report_sha256")
    if not expected_report_sha or report_sha != expected_report_sha:
        raise ValueError("报告内容与 scan 中的验证哈希不一致，请重新验证")
    if verification_receipt.get("report_sha256") != report_sha:
        raise ValueError("报告内容与验证回执哈希不一致，请重新验证")
    if verification_receipt.get("verification_passed") is not True:
        raise ValueError("验证回执未通过，禁止登记交付")
    if verification_receipt.get("delivery_status") != scan.get("delivery_status"):
        raise ValueError("scan 与验证回执的交付状态不一致")

    output_path = output_path or report_path + ".delivery.json"
    stable = {
        "schema_version": 1,
        "run_id": run_id,
        "delivery_status": scan.get("delivery_status"),
        "actionable": scan.get("actionable") is True,
        "blockers": [
            {"gate": name, "status": gate.get("status"), "reason": gate.get("reason") or gate.get("reasons")}
            for name, gate in (scan.get("gates") or {}).items()
            if gate.get("pass") is not True
        ],
        "artifacts": {
            "manifest": {"path": receipt_path(manifest_path)},
            "scan": {"path": receipt_path(scan_path), "sha256": state.sha256_file(scan_path)},
            "report": {"path": receipt_path(report_path), "sha256": report_sha},
            "verification_receipt": {
                "path": receipt_path(verification_receipt_path),
                "sha256": state.sha256_file(verification_receipt_path),
            },
        },
    }
    leaked = absolute_path_fields(stable)
    if leaked:
        raise ValueError(ABSOLUTE_PATH_MESSAGE)
    existing = state.read_json(output_path)
    if existing:
        comparable = {key: value for key, value in existing.items() if key != "delivered_at"}
        if comparable != stable:
            raise ValueError(f"交付回执冲突，禁止覆盖：{output_path}")
        delivery = existing
    else:
        delivery = {**stable, "delivered_at": state.utc_now()}
        state.atomic_write_json(output_path, delivery)

    recorded = {"delivery": {"path": receipt_path(output_path), "sha256": state.sha256_file(output_path)}}
    if absolute_path_fields(recorded):
        raise ValueError(ABSOLUTE_PATH_MESSAGE)
    if manifest.get("stage") != "DELIVERED":
        state.transition(manifest_path, "DELIVERED", artifacts=recorded)
    return delivery


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--scan", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--verification-receipt", required=True)
    parser.add_argument("--out")
    args = parser.parse_args()
    result = deliver(args.manifest, args.scan, args.report, args.verification_receipt, args.out)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
