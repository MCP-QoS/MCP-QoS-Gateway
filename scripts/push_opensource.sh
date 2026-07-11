#!/bin/bash
# Open-source release push for MCP-QoS.
#  * secret-vetted: no .env/keys/tokens (only a local dev Postgres password)
#  * paper/ stays local; handbook included
#  * ALL commits re-authored to a single identity (no sriram / SRM emails)
#  * Claude co-author scrubbed from every commit
#  * pushes to main
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
REMOTE_URL="https://github.com/MCP-QoS/MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures.git"
NAME="Sudharsanselvaraj"
EMAIL="178299750+Sudharsanselvaraj@users.noreply.github.com"   # GitHub no-reply, hides personal email

echo "== 0/6 identity for the release commit =="
git config user.name  "$NAME"
git config user.email "$EMAIL"

echo "== 1/6 stop tracking paper/ (files stay on disk) =="
git rm -r --cached --quiet paper 2>/dev/null && echo "  paper/ untracked" || echo "  paper/ not tracked"

echo "== 2/6 stage everything except ignored (handbook forced in) =="
git add -A
git add -f handbook/*.pdf handbook/build_pdf.py 2>/dev/null || true
echo "  staged: $(git diff --cached --numstat | wc -l | tr -d ' ') files"

echo "== 3/6 commit the release (no co-author) =="
git commit -m "Open-source release: framework, experiments E11-E14, handbook (paper excluded)

- LICENSE (MIT), CONTRIBUTING.md, CODE_OF_CONDUCT.md; README open-source section
- Stop tracking paper/ (draft manuscript + figures stay local)
- Include the Research Handbook (4 volumes: markdown + built PDF + build script)
- New: E13 mechanism ablation (+opaque limiter), E14 bursty load, adaptive
  concurrency-limiter baseline, multi-rep RQ6/RQ7 runners + aggregators
- Analysis: stability / RQ3 / burst / latency-box / scale-heatmap figure generators" \
  && echo "  committed" || echo "  nothing new to commit"

echo "== 4/6 rewrite ALL history: single author + strip Claude co-author =="
FILTER_BRANCH_SQUELCH_WARNING=1 git filter-branch -f --prune-empty \
  --env-filter "
    export GIT_AUTHOR_NAME='$NAME'
    export GIT_AUTHOR_EMAIL='$EMAIL'
    export GIT_COMMITTER_NAME='$NAME'
    export GIT_COMMITTER_EMAIL='$EMAIL'
  " \
  --msg-filter \
  'sed -e "/Co-authored-by: *Claude/Id" -e "/Generated with .*Claude Code/Id" -e "/^[[:space:]]*🤖/d"' \
  -- --all >/dev/null 2>&1 && echo "  history rewritten"
git for-each-ref --format='%(refname)' refs/original/ | xargs -r -n1 git update-ref -d 2>/dev/null
echo "  authors now: $(git log --format='%an <%ae>' | sort -u | tr '\n' ' ')"
echo "  commits crediting Claude: $(git log --regexp-ignore-case --grep='Co-authored-by: Claude' --oneline | wc -l | tr -d ' ')"

echo "== 5/6 branch -> main, set remote =="
git branch -M main
git remote add origin "$REMOTE_URL" 2>/dev/null || git remote set-url origin "$REMOTE_URL"

echo "== 6/6 push to main =="
if git push -u origin main; then
  echo "PUSHED-OK  ->  $REMOTE_URL  (branch main)"
else
  echo "PUSH-FAILED — if non-fast-forward (auto README on the empty repo), run:"
  echo "   git push -u origin main --force"
  echo "If auth: use a GitHub Personal Access Token as the password when prompted."
fi
