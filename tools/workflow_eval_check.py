#!/usr/bin/env python3
"""Workflow run steps must not use eval.

090a0b4 recorded that nvda-earner-auto.yml should invoke earner.py as a bash
array. The default branch still builds a string and runs `eval $CMD`, so a
quarter or price value is executed as shell. The error names the array form.
"""
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVAL = re.compile(r"(^|[;&|])\s*eval\b")
MESSAGE = (
    "do not eval a workflow command. "
    "Build a bash array and run \"${ARGS[@]}\"."
)


def scan_text(rel, text):
    findings = []
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.lstrip()
        if stripped.startswith("#"):
            continue
        if EVAL.search(line):
            findings.append((f"{rel}:{number}", MESSAGE))
    return findings


def scan(root):
    directory = os.path.join(root, ".github", "workflows")
    findings = []
    for name in sorted(os.listdir(directory)):
        if not name.endswith((".yml", ".yaml")):
            continue
        path = os.path.join(directory, name)
        rel = os.path.relpath(path, root)
        with open(path, encoding="utf-8") as handle:
            findings.extend(scan_text(rel, handle.read()))
    return findings


def main():
    findings = scan(REPO)
    if not findings:
        print("workflow eval ok")
        return 0
    for where, msg in findings:
        print(f"{where}: {msg}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
