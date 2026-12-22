"""
MCP server scanner — the engine behind `mcpqos scan`.

Connects to an MCP server the way an agent would, completes the `initialize` handshake,
pulls the full `tools/list` (names + descriptions + schemas + annotations), and hands the
definitions to the trust pipeline (poison scan + annotation honesty + rug-pull pin) to
produce a Scorecard. No tool is ever *called* — scanning is read-only reconnaissance of the
advertised surface.

Three sources, so it works with or without a live server:
  * http   — a Streamable-HTTP MCP endpoint (e.g. another MCP-QoS proxy, or any HTTP server
             that answers JSON-RPC `initialize` / `tools/list` at a URL).
  * stdio  — spawn a local server ("npx -y @modelcontextprotocol/server-filesystem /tmp")
             and drive it over newline-delimited JSON-RPC (same mechanism as the E11 bridge).
  * file   — a saved tools/list JSON (`{"tools": [...]}` or a bare list). Lets anyone audit
             a definition dump offline and keeps the scanner testable without a network.
"""
from __future__ import annotations

import asyncio
import json

from mcpqos.trust.poison import SEV_RANK
from mcpqos.trust.registry import ToolRegistry
from mcpqos.trust.scorecard import Scorecard, build_scorecard

PROTOCOL_VERSION = "2024-11-05"


# --------------------------------------------------------------------------- sources
async def _tools_via_http(url: str, timeout: float = 15.0) -> list[dict]:
    import httpx
    async with httpx.AsyncClient(timeout=timeout) as client:
        await client.post(url, json={
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": PROTOCOL_VERSION, "capabilities": {},
                       "clientInfo": {"name": "mcpqos-scan", "version": "1"}}})
        r = await client.post(url, json={"jsonrpc": "2.0", "id": 2,
                                         "method": "tools/list", "params": {}})
        data = r.json()
    result = data.get("result") or {}
    return _coerce_tools(result.get("tools", []))


async def _tools_via_stdio(cmd: list[str], timeout: float = 30.0) -> list[dict]:
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL)

    async def rpc(mid: int, method: str, params: dict) -> dict:
        assert proc.stdin and proc.stdout
        proc.stdin.write((json.dumps(
            {"jsonrpc": "2.0", "id": mid, "method": method, "params": params}) + "\n").encode())
        await proc.stdin.drain()
        while True:
            line = await asyncio.wait_for(proc.stdout.readline(), timeout)
            if not line:
                raise RuntimeError("server closed stdout during handshake")
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            if msg.get("id") == mid:
                return msg

    def notify(method: str) -> None:
        assert proc.stdin
        proc.stdin.write((json.dumps({"jsonrpc": "2.0", "method": method, "params": {}}) + "\n").encode())

    try:
        await rpc(1, "initialize", {
            "protocolVersion": PROTOCOL_VERSION, "capabilities": {},
            "clientInfo": {"name": "mcpqos-scan", "version": "1"}})
        notify("notifications/initialized")
        listed = await rpc(2, "tools/list", {})
    finally:
        if proc.returncode is None:
            proc.terminate()
    return _coerce_tools((listed.get("result") or {}).get("tools", []))


def _tools_via_file(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, dict):
        # accept {"tools": [...]}, or a JSON-RPC {"result": {"tools": [...]}}
        if "tools" in data:
            data = data["tools"]
        elif "result" in data and isinstance(data["result"], dict):
            data = data["result"].get("tools", [])
    return _coerce_tools(data)


def _coerce_tools(tools) -> list[dict]:
    """The reference server returns bare tool *names*; real servers return dicts. Normalize
    both to a list of dicts so the pipeline has a uniform shape."""
    out: list[dict] = []
    for t in tools or []:
        if isinstance(t, str):
            out.append({"name": t, "description": "", "inputSchema": {}})
        elif isinstance(t, dict):
            out.append(t)
    return out


# ----------------------------------------------------------------------------- scan
def scan(source: str, target: str, *, name: str | None = None,
         pin: bool = True, registry: ToolRegistry | None = None) -> Scorecard:
    """Scan an MCP server and return its Scorecard.

    source: "http" | "stdio" | "file"
    target: url (http) | shell command string (stdio) | path (file)
    name:   label for the server in the scorecard (defaults to the target)
    pin:    also run rug-pull detection via ToolRegistry (adds change findings)
    """
    server_name = name or target
    transport = source
    endpoint = target if source == "http" else ""

    if source == "http":
        tools = asyncio.run(_tools_via_http(target))
    elif source == "stdio":
        cmd = target if isinstance(target, list) else target.split()
        tools = asyncio.run(_tools_via_stdio(cmd))
    elif source == "file":
        tools = _tools_via_file(target)
        transport = "file"
    else:
        raise ValueError(f"unknown scan source: {source!r} (use http|stdio|file)")

    extra = None
    if pin:
        reg = registry or ToolRegistry()
        extra = reg.check_server(server_name, tools)

    return build_scorecard(server_name, tools, transport=transport,
                           endpoint=endpoint, extra_findings=extra)


def render_text(card: Scorecard, color: bool = True) -> str:
    """Human-readable scorecard for the terminal."""
    G, R, Y, DIM, RST = (("\033[32m", "\033[31m", "\033[33m", "\033[2m", "\033[0m")
                         if color else ("", "", "", "", ""))
    grade_color = G if card.grade in ("A", "B") else (Y if card.grade in ("C", "D") else R)
    lines = [
        f"{DIM}MCP-QoS trust scan{RST}  ·  {card.server}",
        f"  Grade: {grade_color}{card.grade}{RST}   Score: {card.score}/100   "
        f"Tools: {card.n_tools}   Transport: {card.transport}",
        f"  {card.summary}",
    ]
    sev_color = {"critical": R, "high": R, "medium": Y, "low": DIM, "info": DIM}
    if card.findings:
        lines.append("")
        for f in sorted(card.findings, key=lambda x: -SEV_RANK.get(x.severity, 0)):
            c = sev_color.get(f.severity, "")
            tool = f" ({f.tool})" if f.tool else ""
            lines.append(f"  {c}[{f.severity.upper():8}]{RST} {f.code}{tool}: {f.message}")
            if f.evidence:
                lines.append(f"             {DIM}evidence: {f.evidence}{RST}")
    return "\n".join(lines)
