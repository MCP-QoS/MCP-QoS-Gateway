#!/bin/bash
# One-time GitHub "About" setup: description, homepage, and topics.
# These are repository SETTINGS (not files), so they need the GitHub API.
#   * If `gh` is installed and authenticated: just run this script.
#   * Otherwise export a token first:  export GITHUB_TOKEN=ghp_xxx   (repo scope)
set -uo pipefail
OWNER="MCP-QoS"
REPO="MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures"
DESC="QoS Runtime and Adaptive Capacity-Identification Framework for Model Context Protocol (MCP) Tool Serving"
HOME_URL="https://mcp-qos.github.io/"
TOPICS='["mcp","model-context-protocol","quality-of-service","agentic-ai","llm","multi-agent","scheduling","admission-control","queueing-theory","systems","middleware","research"]'

if command -v gh >/dev/null 2>&1; then
  echo "using gh CLI"
  gh repo edit "$OWNER/$REPO" --description "$DESC" --homepage "$HOME_URL" \
    --add-topic mcp --add-topic model-context-protocol --add-topic quality-of-service \
    --add-topic agentic-ai --add-topic llm --add-topic multi-agent --add-topic scheduling \
    --add-topic admission-control --add-topic queueing-theory --add-topic systems \
    --add-topic middleware --add-topic research
  echo "About set via gh."
  exit 0
fi

: "${GITHUB_TOKEN:?Set GITHUB_TOKEN (a PAT with repo scope) or install gh, then re-run.}"
API="https://api.github.com/repos/$OWNER/$REPO"
echo "setting description + homepage..."
curl -sf -X PATCH "$API" \
  -H "Authorization: Bearer $GITHUB_TOKEN" -H "Accept: application/vnd.github+json" \
  -d "{\"description\":\"$DESC\",\"homepage\":\"$HOME_URL\"}" >/dev/null && echo "  ok"
echo "setting topics..."
curl -sf -X PUT "$API/topics" \
  -H "Authorization: Bearer $GITHUB_TOKEN" -H "Accept: application/vnd.github.mercy-preview+json" \
  -d "{\"names\":$TOPICS}" >/dev/null && echo "  ok"
echo "About set via API."
