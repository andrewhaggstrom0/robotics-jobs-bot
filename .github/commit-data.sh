#!/usr/bin/env bash
# Usage: commit-data.sh FILE MESSAGE. Commits one data file and pushes, retrying if main moved.
set -euo pipefail
git config user.name "robotics-jobs-bot"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git add "$1"
git diff --cached --quiet && { echo "No change to $1"; exit 0; }
git commit -qm "$2"
for i in 1 2 3 4 5; do
  git pull --rebase --autostash -q origin main && git push -q origin HEAD:main && exit 0
  sleep $((i * 3))
done
echo "Could not push $1" >&2
exit 1
