"""
stdio ↔ HTTP MCP bridge — lets the MCP-QoS proxy front *real*, off-the-shelf MCP servers.

The proxy speaks Streamable-HTTP MCP (`POST /mcp` with a JSON-RPC `tools/call`), but the
official servers (filesystem, postgres, …) speak **stdio**. This bridge spawns each real
server as a subprocess, completes the MCP `initialize` handshake, discovers its tools, and
multiplexes concurrent `tools/call` requests over the server's stdin/stdout using
newline-delimited JSON-RPC with an id→Future map — so many calls can be in flight at once and
real backend contention (e.g. a bounded Postgres pool) manifests through a real MCP server.

This makes the E11 real-world experiment possible without changing the proxy: point the proxy
at this bridge (`MCP_SERVER_URL=http://127.0.0.1:8020/mcp`).

    MCP_BRIDGE_FS_DIR=/tmp/mcp_fs MCP_BRIDGE_PG_URL=postgresql://u@127.0.0.1:5433/mcpqos \
        uvicorn backends.mcp_bridge.server:app --host 127.0.0.1 --port 8020
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

PROTOCOL_VERSION = "2024-11-05"
RPC_TIMEOUT = float(os.environ.get("MCP_BRIDGE_TIMEOUT", "120"))
# Opt-in: add server_exec_ms (time inside the stdio server, incl. any pool wait) to results, the
# field our reference server reports and the gradient limiter reads. Off-the-shelf servers omit it.
REPORT_TIMING = os.environ.get("MCP_BRIDGE_TIMING", "0") == "1"


class MCPServer:
    """One real stdio MCP server subprocess, driven over newline-delimited JSON-RPC."""

    def __init__(self, name: str, cmd: list[str]):
        self.name = name
        self.cmd = cmd
        self.proc: asyncio.subprocess.Process | None = None
        self._id = 0
        self._pending: dict[int, asyncio.Future] = {}
        self._wlock = asyncio.Lock()
        self.tools: list[str] = []
        self.tool_defs: list[dict] = []   # full MCP tool definitions (for tools/list + scanning)
        self.ready = False

    async def start(self) -> None:
        self.proc = await asyncio.create_subprocess_exec(
            *self.cmd, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            limit=64 * 1024 * 1024)   # default 64 KiB: one larger result line killed the reader
        asyncio.create_task(self._read_stdout())
        asyncio.create_task(self._drain_stderr())
        # MCP handshake: initialize → notifications/initialized → tools/list.
        await self._request("initialize", {
            "protocolVersion": PROTOCOL_VERSION, "capabilities": {},
            "clientInfo": {"name": "mcp-qos-bridge", "version": "1"}})
        await self._notify("notifications/initialized")
        listed = await self._request("tools/list", {})
        self.tool_defs = listed.get("tools", [])
        self.tools = [t["name"] for t in self.tool_defs]
        self.ready = True

    async def _read_stdout(self) -> None:
        assert self.proc and self.proc.stdout
        while True:
            line = await self.proc.stdout.readline()
            if not line:
                break
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            mid = msg.get("id")
            if mid is not None:
                fut = self._pending.pop(mid, None)
                if fut and not fut.done():
                    fut.set_result(msg)

    async def _drain_stderr(self) -> None:
        assert self.proc and self.proc.stderr
        while True:
            line = await self.proc.stderr.readline()
            if not line:
                break  # servers log their banner/warnings here; ignore

    async def _write(self, obj: dict) -> None:
        assert self.proc and self.proc.stdin
        data = (json.dumps(obj) + "\n").encode()
        async with self._wlock:            # keep each JSON-RPC line atomic on stdin
            self.proc.stdin.write(data)
            await self.proc.stdin.drain()

    async def _send(self, method: str, params: dict) -> asyncio.Future:
        self._id += 1
        rid = self._id
        fut: asyncio.Future = asyncio.get_event_loop().create_future()
        self._pending[rid] = fut
        await self._write({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        return fut

    async def _request(self, method: str, params: dict, timeout: float = RPC_TIMEOUT) -> dict:
        fut = await self._send(method, params)
        msg = await asyncio.wait_for(fut, timeout)
        if "error" in msg:
            raise RuntimeError(msg["error"])
        return msg.get("result", {})

    async def _notify(self, method: str, params: dict | None = None) -> None:
        await self._write({"jsonrpc": "2.0", "method": method, "params": params or {}})

    async def call_tool(self, name: str, arguments: dict, timeout: float = RPC_TIMEOUT) -> dict:
        """Return the raw JSON-RPC response message (result or error)."""
        fut = await self._send("tools/call", {"name": name, "arguments": arguments})
        return await asyncio.wait_for(fut, timeout)


def _configured_servers() -> list[MCPServer]:
    """Real MCP servers to front. Defaults are the official filesystem + postgres servers."""
    fs_dir = os.environ.get("MCP_BRIDGE_FS_DIR", "/tmp/mcp_qos_fs")
    os.makedirs(fs_dir, exist_ok=True)
    pg_url = os.environ.get("MCP_BRIDGE_PG_URL",
                            f"postgresql://{os.environ.get('USER', 'postgres')}@127.0.0.1:5433/mcpqos")
    servers = [
        MCPServer("filesystem", ["npx", "-y", "@modelcontextprotocol/server-filesystem", fs_dir]),
        MCPServer("postgres", ["npx", "-y", "@modelcontextprotocol/server-postgres", pg_url]),
    ]
    # Allow disabling one (e.g. MCP_BRIDGE_ONLY=postgres) for isolated tests.
    only = os.environ.get("MCP_BRIDGE_ONLY")
    if only:
        servers = [s for s in servers if s.name in only.split(",")]
    return servers


STATE: dict = {"servers": [], "route": {}}  # tool name -> MCPServer


@asynccontextmanager
async def lifespan(app: FastAPI):
    servers = _configured_servers()
    for s in servers:
        try:
            await s.start()
            for tool in s.tools:
                STATE["route"].setdefault(tool, s)  # first server to expose a tool owns it
        except Exception as e:  # noqa: BLE001 — surface which server failed via /healthz
            s.ready = False
            s.tools = [f"<start failed: {e}>"]
    STATE["servers"] = servers
    yield
    for s in servers:
        if s.proc and s.proc.returncode is None:
            s.proc.terminate()


app = FastAPI(lifespan=lifespan)


@app.get("/healthz")
async def healthz() -> dict:
    return {
        "ready": all(s.ready for s in STATE["servers"]) and bool(STATE["servers"]),
        "servers": [{"name": s.name, "ready": s.ready, "tools": s.tools} for s in STATE["servers"]],
        "routes": sorted(STATE["route"].keys()),
    }


@app.post("/mcp")
async def mcp(request: Request):
    """Forward a JSON-RPC tools/call to the real server that owns the tool. Also answers
    initialize / tools/list by aggregating across every fronted real server, so an agent (or
    the MCP-QoS proxy in front of us) sees one unified, scannable tool surface."""
    body = await request.json()
    cid = body.get("id")
    method = body.get("method")

    if cid is None and method:                       # notification — ack, nothing to route.
        return JSONResponse({}, status_code=202)
    if method == "initialize":
        return JSONResponse({"jsonrpc": "2.0", "id": cid, "result": {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "mcp-qos-bridge", "version": "1"}}})
    if method == "tools/list":
        agg: list[dict] = []
        for s in STATE["servers"]:
            agg.extend(s.tool_defs)
        return JSONResponse({"jsonrpc": "2.0", "id": cid, "result": {"tools": agg}})

    params = body.get("params") or {}
    tool = params.get("name")
    server = STATE["route"].get(tool)
    if server is None or not server.ready:
        return JSONResponse({"jsonrpc": "2.0", "id": cid,
                             "error": {"code": -32601, "message": f"no server for tool {tool!r}"}})
    try:
        t0 = time.perf_counter()
        msg = await server.call_tool(tool, params.get("arguments") or {})
        server_ms = (time.perf_counter() - t0) * 1000.0
        # Rewrite the server's internal id back to the client's id and pass result/error through.
        out = {"jsonrpc": "2.0", "id": cid}
        if "error" in msg:
            out["error"] = msg["error"]
        else:
            out["result"] = msg.get("result", {})
            if REPORT_TIMING:
                out["result"]["server_exec_ms"] = round(server_ms, 3)
        return JSONResponse(out)
    except asyncio.TimeoutError:
        return JSONResponse({"jsonrpc": "2.0", "id": cid,
                             "error": {"code": -32000, "message": "backend timeout"}})
