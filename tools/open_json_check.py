#!/usr/bin/env python3
"""Reject json.load(open(...)). The file handle is left to the garbage collector.

Use load_json() from tools/json_load.py. Four files are capped, not cleared:
the unmerged options closed-loop branch rewrites them, so this branch does not.
"""
import ast
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MESSAGE = (
    "json.load(open(...)) does not close the file. "
    "Use load_json() from tools/json_load.py."
)
# Counts on claude/install-claude-hud-d51E6. The options closed-loop branch
# rewrites these files and already removes the calls. Growing past the cap fails.
OWNED_CAP = {
    "tools/scan.py": 1,
    "tools/option_quote.py": 7,
    "tools/verify_scan.py": 1,
    "tests/test_options_regression.py": 7,
}
SCAN_ROOTS = ("tools", "scripts", "tests")


def _is_bare_open(node):
    if not isinstance(node, ast.Call) or node.keywords or len(node.args) != 1:
        return False
    func = node.func
    if not (isinstance(func, ast.Attribute) and func.attr == "load"
            and isinstance(func.value, ast.Name) and func.value.id == "json"):
        return False
    opened = node.args[0]
    return isinstance(opened, ast.Call) and isinstance(opened.func, ast.Name) and opened.func.id == "open"


def calls_in(text):
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None
    return [node.lineno for node in ast.walk(tree) if _is_bare_open(node)]


def scan_text(rel, text):
    lines = calls_in(text)
    if lines is None:
        return [(rel, "Python syntax error while checking for json.load(open(...)). " + MESSAGE)]
    cap = OWNED_CAP.get(rel)
    if cap is None:
        return [(f"{rel}:{line}", MESSAGE) for line in lines]
    if len(lines) > cap:
        return [(rel, f"{len(lines)} json.load(open(...)) calls, cap is {cap}. " + MESSAGE)]
    return []


def scan(root):
    findings = []
    for folder in SCAN_ROOTS:
        base = os.path.join(root, folder)
        for dirpath, _, files in os.walk(base):
            for name in sorted(files):
                if not name.endswith(".py"):
                    continue
                path = os.path.join(dirpath, name)
                rel = os.path.relpath(path, root)
                with open(path, encoding="utf-8") as handle:
                    findings.extend(scan_text(rel, handle.read()))
    return findings


def main():
    findings = scan(REPO)
    if not findings:
        print("json load ok")
        return 0
    for where, msg in findings:
        print(f"{where}: {msg}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
