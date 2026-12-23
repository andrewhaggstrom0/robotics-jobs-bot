#!/usr/bin/env bash
# Creates the GitHub repo, turns on Pages, and adds the approval step. Safe to run again.
#   bash setup.sh [repo-name]
set -euo pipefail
cd "$(dirname "$0")"
NAME="${1:-robotics-jobs-bot}"
command -v gh >/dev/null || { echo "Install the GitHub CLI first: brew install gh"; exit 1; }
gh auth status >/dev/null 2>&1 || gh auth login --scopes repo,workflow
# Uploading workflow files needs the "workflow" permission, which a plain gh login lacks.
if ! gh api -i user 2>/dev/null | grep -i '^x-oauth-scopes:' | grep -qw workflow; then
  echo "GitHub needs one more permission (workflow). Follow the prompt to approve it."
  gh auth refresh -h github.com -s repo,workflow
fi
ME=$(gh api user -q .login); ID=$(gh api user -q .id); REPO="$ME/$NAME"

[ -d .git ] || git init -q -b main
git add -A
git diff --cached --quiet || git commit -qm "Robotics jobs bot"
if ! gh repo view "$REPO" >/dev/null 2>&1; then
  # Public, because Pages and approval rules are free only on public repos.
  # Secrets stay encrypted and are never visible in the repo.
  gh repo create "$REPO" --public
fi
git remote get-url origin >/dev/null 2>&1 || git remote add origin "https://github.com/$REPO.git"

gh api "repos/$REPO/pages" >/dev/null 2>&1 \
  || gh api -X POST "repos/$REPO/pages" -f build_type=workflow >/dev/null 2>&1 || PAGES_LATER=1
gh auth setup-git
git fetch -q origin
if git rev-parse -q --verify origin/main >/dev/null; then git pull -q --rebase origin main; fi
git push -u origin main
[ -z "${PAGES_LATER:-}" ] || gh api -X POST "repos/$REPO/pages" -f build_type=workflow >/dev/null

gh api -X PUT "repos/$REPO/environments/instagram" --input - >/dev/null <<JSON
{"reviewers":[{"type":"User","id":$ID}],"deployment_branch_policy":null}
JSON

sleep 5
gh workflow run daily.yml --repo "$REPO"
echo
echo "Done. First run: https://github.com/$REPO/actions"
echo "Jobs page after it finishes: $(gh api "repos/$REPO/pages" -q .html_url)"
echo "Nothing goes to Instagram until you set PUBLISH_ENABLED (README, step 4)."
