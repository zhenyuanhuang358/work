#!/usr/bin/env bash
# Write the index to $GITHUB_REF_NAME. This is the only workflow write-back.
set -euo pipefail

message=${1:?usage: scripts/commit_back.sh "commit message"}
ref=${GITHUB_REF_NAME:?GITHUB_REF_NAME is required}

git config user.name "github-actions[bot]"
git config user.email "github-actions[bot]@users.noreply.github.com"

if git diff --cached --quiet; then
  echo "nothing to commit"
  exit 0
fi

git -c commit.gpgsign=false commit -m "$message"

for attempt in 1 2 3 4 5; do
  if ! git -c rebase.autoStash=false pull --rebase origin "$ref"; then
    echo "::error::git pull --rebase failed; this run was not written back"
    exit 1
  fi
  if git push origin "HEAD:${ref}"; then
    exit 0
  fi
  echo "push rejected, retry ${attempt}"
  sleep $((attempt * 3))
done

echo "::error::push failed after 5 retries; this run was not written back"
exit 1
