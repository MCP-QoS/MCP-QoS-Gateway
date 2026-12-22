"""
Agent discovery — find the AI agents installed on this machine and the MCP servers they are
*already* configured to trust, so they can all be trust-scanned in one pass.

The security story so far is "point the gateway at a server and scan it." But a real user
already has several agents (Claude Code, Claude Desktop, Cursor, Codex, Windsurf, Continue,
Cline, Gemini CLI) each with its own list of MCP servers in its own config file. Those are the
servers that will actually run against their data — and most people have never audited them.

This module reads those config files (read-only), normalizes every configured server to a
uniform shape, and hands them to the same scanner the gateway uses. Nothing is executed here;
we only parse configuration the user already wrote.

Each discovered server is normalized to:
    {agent, scope, name, transport: "stdio"|"http"|"sse", target, source_file}
where `target` is a shell command (stdio) or a URL (http/sse) — exactly what trust.scanner.scan
consumes (source "stdio"/"http").
"""
from __future__ import annotations

import json
import os

HOME = os.path.expanduser("~")


def _norm_server(agent: str, scope: str, name: str, spec: dict, source: str) -> dict | None:
    """Normalize one agent-specific server spec to the common shape."""
    if not isinstance(spec, dict):
        return None
    # stdio: {command, args, env}
    if spec.get("command"):
        args = spec.get("args") or []
        target = " ".join([str(spec["command"]), *[str(a) for a in args]]).strip()
        transport = "stdio"
    else:
        url = spec.get("url") or spec.get("httpUrl") or spec.get("serverUrl")
        if not url:
            return None
        target = str(url)
        t = (spec.get("type") or spec.get("transport") or "http").lower()
        transport = "sse" if "sse" in t else "http"
    return {"agent": agent, "scope": scope, "name": name,
            "transport": transport, "target": target, "source_file": source}


def _load_json(path: str) -> dict | None:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None


def _from_mcpservers(agent: str, path: str, scope: str = "user") -> list[dict]:
    """The common case: a JSON file with a top-level `mcpServers` object."""
    data = _load_json(path)
    if not isinstance(data, dict):
        return []
    out: list[dict] = []
    for name, spec in (data.get("mcpServers") or {}).items():
        s = _norm_server(agent, scope, name, spec, path)
        if s:
            out.append(s)
    return out


def _claude_code() -> dict:
    """Claude Code: ~/.claude.json holds a global `mcpServers` plus per-project overrides."""
    path = os.path.join(HOME, ".claude.json")
    data = _load_json(path)
    servers: list[dict] = []
    if isinstance(data, dict):
        for name, spec in (data.get("mcpServers") or {}).items():
            s = _norm_server("Claude Code", "global", name, spec, path)
            if s:
                servers.append(s)
        for proj, pconf in (data.get("projects") or {}).items():
            if not isinstance(pconf, dict):
                continue
            for name, spec in (pconf.get("mcpServers") or {}).items():
                s = _norm_server("Claude Code", f"project:{os.path.basename(proj) or proj}",
                                 name, spec, path)
                if s:
                    servers.append(s)
    return {"agent": "Claude Code", "config_path": path,
            "installed": os.path.exists(path), "servers": servers}


def _simple(agent: str, path: str) -> dict:
    return {"agent": agent, "config_path": path, "installed": os.path.exists(path),
            "servers": _from_mcpservers(agent, path)}


def _codex() -> dict:
    """Codex CLI (OpenAI): ~/.codex/config.toml with [mcp_servers.<name>] tables."""
    path = os.path.join(HOME, ".codex", "config.toml")
    servers: list[dict] = []
    if os.path.exists(path):
        try:
            import tomllib
            with open(path, "rb") as fh:
                data = tomllib.load(fh)
            for name, spec in (data.get("mcp_servers") or {}).items():
                s = _norm_server("Codex", "user", name, spec, path)
                if s:
                    servers.append(s)
        except Exception:  # noqa: BLE001 -- malformed toml / missing tomllib
            pass
    return {"agent": "Codex", "config_path": path, "installed": os.path.exists(path),
            "servers": servers}


# agent -> config file (the ones that are just {"mcpServers": {...}} JSON)
_SIMPLE_AGENTS = [
    ("Claude Desktop", os.path.join(HOME, "Library", "Application Support", "Claude",
                                    "claude_desktop_config.json")),
    ("Cursor", os.path.join(HOME, ".cursor", "mcp.json")),
    ("Windsurf", os.path.join(HOME, ".codeium", "windsurf", "mcp_config.json")),
    ("Continue", os.path.join(HOME, ".continue", "config.json")),
    ("Gemini CLI", os.path.join(HOME, ".gemini", "settings.json")),
    ("Cline (VS Code)", os.path.join(
        HOME, "Library", "Application Support", "Code", "User", "globalStorage",
        "saoudrizwan.claude-dev", "settings", "cline_mcp_settings.json")),
    ("VS Code", os.path.join(HOME, "Library", "Application Support", "Code", "User", "mcp.json")),
]


def discover_agents(include_empty: bool = False) -> list[dict]:
    """Discover installed agents and their configured MCP servers.

    Returns a list of {agent, config_path, installed, servers[]}. By default only agents whose
    config file exists are returned; pass include_empty=True to list every probed location."""
    agents = [_claude_code(), _codex()]
    for name, path in _SIMPLE_AGENTS:
        agents.append(_simple(name, path))
    if not include_empty:
        agents = [a for a in agents if a["installed"]]
    return agents


def flat_servers(agents: list[dict] | None = None) -> list[dict]:
    """All discovered servers across all agents, flattened (deduplicated by target)."""
    agents = agents if agents is not None else discover_agents()
    seen: set[str] = set()
    out: list[dict] = []
    for a in agents:
        for s in a["servers"]:
            key = f"{s['transport']}:{s['target']}"
            if key not in seen:
                seen.add(key)
                out.append(s)
    return out
