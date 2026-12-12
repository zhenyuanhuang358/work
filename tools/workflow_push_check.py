#!/usr/bin/env python3
"""Workflow write-back has one implementation: scripts/commit_back.sh.

Inlining git commit, git pull, or git push is how a run gets dropped when the
remote has moved. The error names the script to call instead.
"""
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INLINE = re.compile(r"\bgit\s+(?:commit|pull|push|rebase)\b")
ADDED = re.compile(r"\bgit\s+add\b")
MESSAGE = (
    "call scripts/commit_back.sh after git add. "
    "Do not inline git commit, git pull, or git push. "
    "A bare git push, a pull onto a hardcoded branch, or '|| true' on rebase "
    "drops the run when the remote has moved."
)


def scan_text(rel, text):
    findings = []
    for number, line in enumerate(text.splitlines(), 1):
        if INLINE.search(line):
            findings.append((f"{rel}:{number}", MESSAGE))
    if ADDED.search(text) and "commit_back.sh" not in text:
        findings.append((rel, "git add does not write the files back. " + MESSAGE))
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
        print("workflow write-back ok")
        return 0
    for where, msg in findings:
        print(f"{where}: {msg}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
