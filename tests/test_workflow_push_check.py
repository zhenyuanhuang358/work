#!/usr/bin/env python3
"""Workflow write-back must go through scripts/commit_back.sh.

The fixture is the fetch-prices step at 685a67c (parent of 509aac7, 2026-09-18):
pull --rebase before add, '|| true' swallowed the dirty-tree failure, then one push.
"""
import os
import subprocess
import tempfile
import textwrap
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys
sys.path.insert(0, os.path.join(REPO, "tools"))
import workflow_push_check as wp  # noqa: E402

# fetch-prices.yml at 685a67c, the run that silently dropped the price cache.
HISTORICAL = textwrap.dedent("""\
          git pull --rebase origin "$GITHUB_REF_NAME" || true
          git add stock_prices.json
          git diff --cached --quiet && echo "nothing to commit" || \\
            git commit -m "chore: refresh stock prices [skip ci]"
          git push origin "HEAD:$GITHUB_REF_NAME"
""")
HISTORICAL_BLOB = "685a67c68c6109a4a8500b8469ffa670b8aa7934:.github/workflows/fetch-prices.yml"


def git(repo, *args, env=None, check=True):
    return subprocess.run(["git", "-C", repo, *args], cwd=repo, env=env, text=True,
                          capture_output=True, check=check)


class WorkflowPushCheck(unittest.TestCase):
    def test_current_workflows_call_the_script(self):
        self.assertEqual(wp.scan(REPO), [])

    def test_historical_fetch_prices_text_is_rejected(self):
        bad = wp.scan_text(".github/workflows/fetch-prices.yml", HISTORICAL)
        self.assertGreaterEqual(len(bad), 3)
        self.assertTrue(all("commit_back.sh" in msg for _, msg in bad))
        flagged = [HISTORICAL.splitlines()[int(where.rsplit(":", 1)[1]) - 1] for where, _ in bad if ":" in where]
        self.assertTrue(any("|| true" in line for line in flagged))
        self.assertTrue(any("git push" in line for line in flagged))
        self.assertTrue(any("git commit" in line for line in flagged))

    def test_historical_blob_is_rejected_when_present(self):
        proc = subprocess.run(["git", "show", HISTORICAL_BLOB], cwd=REPO, text=True, capture_output=True)
        if proc.returncode != 0:
            self.skipTest("historical blob not in this clone")
        bad = wp.scan_text(".github/workflows/fetch-prices.yml", proc.stdout)
        self.assertTrue(bad)
        self.assertTrue(all("commit_back.sh" in msg for _, msg in bad))
        self.assertIn("|| true", proc.stdout)

    def test_add_or_true_is_allowed_beside_the_script(self):
        text = 'git add foo || true\nbash scripts/commit_back.sh "msg"\n'
        self.assertEqual(wp.scan_text("nvda.yml", text), [])

    def test_swallowed_rebase_onto_main_is_rejected(self):
        text = "git pull --rebase origin main || true\ngit push\n"
        bad = wp.scan_text(".github/workflows/fetch-research-data.yml", text)
        self.assertEqual(len(bad), 2)
        self.assertTrue(all("commit_back.sh" in msg for _, msg in bad))

    def test_self_check_runs_the_rule(self):
        import self_check
        self_check.QUIET = True
        self_check.findings.clear()
        self_check.check_workflow_push()
        self.assertEqual(self_check.findings, [])


class CommitBack(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.origin = os.path.join(self.tmp.name, "origin.git")
        self.env = os.environ.copy()
        self.env.update({
            "GIT_AUTHOR_NAME": "test",
            "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "test",
            "GIT_COMMITTER_EMAIL": "test@example.com",
            "GITHUB_REF_NAME": "main",
        })
        subprocess.run(["git", "init", "--bare", "-b", "main", self.origin], check=True, capture_output=True)
        self.seed = os.path.join(self.tmp.name, "seed")
        subprocess.run(["git", "clone", self.origin, self.seed], check=True, capture_output=True)
        self._config(self.seed)
        with open(os.path.join(self.seed, "README"), "w", encoding="utf-8") as handle:
            handle.write("seed\n")
        with open(os.path.join(self.seed, "stock_prices.json"), "w", encoding="utf-8") as handle:
            handle.write("old\n")
        git(self.seed, "add", "README", "stock_prices.json", env=self.env)
        git(self.seed, "commit", "-m", "seed", env=self.env)
        git(self.seed, "push", "origin", "HEAD:main", env=self.env)

    def tearDown(self):
        self.tmp.cleanup()

    def _config(self, repo):
        git(repo, "config", "user.name", "test")
        git(repo, "config", "user.email", "test@example.com")
        git(repo, "config", "commit.gpgsign", "false")
        git(repo, "config", "rebase.autoStash", "false")

    def _clone(self, name):
        path = os.path.join(self.tmp.name, name)
        subprocess.run(["git", "clone", self.origin, path], check=True, capture_output=True)
        self._config(path)
        return path

    def test_old_pattern_drops_the_run_and_script_keeps_it(self):
        worker = self._clone("worker")
        moved = self._clone("moved")
        with open(os.path.join(moved, "a.txt"), "w", encoding="utf-8") as handle:
            handle.write("remote moved\n")
        git(moved, "add", "a.txt", env=self.env)
        git(moved, "commit", "-m", "remote moved", env=self.env)
        git(moved, "push", "origin", "HEAD:main", env=self.env)
        target = os.path.join(worker, "stock_prices.json")
        with open(target, "w", encoding="utf-8") as handle:
            handle.write("{}\n")
        old = subprocess.run(
            ["bash", "-c",
             'git -c rebase.autoStash=false pull --rebase origin "$GITHUB_REF_NAME" || true\n'
             'git add stock_prices.json\n'
             'git commit -m "chore: refresh stock prices [skip ci]"\n'
             'git push origin "HEAD:$GITHUB_REF_NAME"\n'],
            cwd=worker, env=self.env, text=True, capture_output=True)
        self.assertNotEqual(old.returncode, 0)
        stale = git(self.origin, "show", "main:stock_prices.json", env=self.env)
        self.assertEqual(stale.stdout, "old\n")

        git(worker, "fetch", "origin", env=self.env)
        git(worker, "reset", "--hard", "origin/main", env=self.env)
        with open(target, "w", encoding="utf-8") as handle:
            handle.write("{}\n")
        git(worker, "add", "stock_prices.json", env=self.env)
        script = os.path.join(REPO, "scripts", "commit_back.sh")
        new = subprocess.run(["bash", script, "chore: refresh stock prices [skip ci]"],
                             cwd=worker, env=self.env, text=True, capture_output=True)
        self.assertEqual(new.returncode, 0, new.stderr)
        fresh = git(self.origin, "show", "main:stock_prices.json", env=self.env)
        self.assertEqual(fresh.stdout, "{}\n")
        listed = git(self.origin, "ls-tree", "-r", "--name-only", "main", env=self.env)
        self.assertIn("a.txt", listed.stdout)

    def test_empty_index_does_not_push(self):
        worker = self._clone("empty")
        before = git(self.origin, "rev-parse", "main", env=self.env).stdout
        script = os.path.join(REPO, "scripts", "commit_back.sh")
        result = subprocess.run(["bash", script, "chore: nothing [skip ci]"],
                                cwd=worker, env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("nothing to commit", result.stdout)
        after = git(self.origin, "rev-parse", "main", env=self.env).stdout
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
