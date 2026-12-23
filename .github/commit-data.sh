#!/usr/bin/env bash
# Usage: commit-data.sh MESSAGE FILE... Commits data files and pushes, retrying if main moved.
set -euo pipefail
git config user.name "robotics-jobs-bot"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
MSG="$1"; shift
git add "$@"
git diff --cached --quiet && { echo "No change to $*"; exit 0; }
git commit -qm "$MSG"
for i in 1 2 3 4 5; do
  git pull --rebase --autostash -q origin main && git push -q origin HEAD:main && exit 0
  sleep $((i * 3))
done
echo "Could not push $*" >&2
exit 1
