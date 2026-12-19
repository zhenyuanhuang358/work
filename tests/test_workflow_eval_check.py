#!/usr/bin/env python3
"""A workflow must not eval a command string.

The fixture is the Run Earner analysis step on claude/install-claude-hud-d51E6
before this change: CMD is built from $QUARTER and $PRICE, then `eval $CMD`.
090a0b4 already named that eval as unsafe; the default branch never received
the array form that landed on main.
"""
import os
import sys
import textwrap
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools"))
import workflow_eval_check as we  # noqa: E402

HISTORICAL = textwrap.dedent("""\
          QUARTER="${{ steps.check.outputs.quarter }}"
          PRICE="${{ steps.check.outputs.price }}"

          CMD="python earner.py NVDA \\"NVIDIA Corporation\\" \\"$QUARTER\\" \\
            --transcript nvda_transcript_new.txt"

          if [ -n "$PRICE" ]; then
            CMD="$CMD --price $PRICE"
          fi

          echo "Running: $CMD"
          eval $CMD
""")


class WorkflowEvalCheck(unittest.TestCase):
    def test_current_workflows_do_not_eval(self):
        self.assertEqual(we.scan(REPO), [])

    def test_historical_nvda_eval_is_rejected(self):
        bad = we.scan_text(".github/workflows/nvda-earner-auto.yml", HISTORICAL)
        self.assertEqual(len(bad), 1)
        self.assertIn("eval $CMD", HISTORICAL.splitlines()[int(bad[0][0].rsplit(":", 1)[1]) - 1])
        self.assertIn('"${ARGS[@]}"', bad[0][1])
        self.assertNotIn("eval $CMD", bad[0][1])

    def test_comment_that_mentions_eval_is_allowed(self):
        text = "          # Use array to avoid eval and shell injection risks\n"
        self.assertEqual(we.scan_text("nvda.yml", text), [])

    def test_array_invocation_is_allowed(self):
        text = '          "${ARGS[@]}"\n'
        self.assertEqual(we.scan_text("nvda.yml", text), [])


if __name__ == "__main__":
    unittest.main()
