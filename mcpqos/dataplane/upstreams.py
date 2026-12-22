"""
Upstream registry — turns the single-target proxy into a real multi-server MCP gateway.

The base proxy forwarded every call to one fixed `MCP_SERVER_URL`. That is enough for the
research experiments (one reference server behind the proxy), but a real agent user wants to
point one guard endpoint at *several* MCP servers — the official filesystem server, a postgres
server, some remote HTTP server — and have the guard aggregate their tools, route each call to
the server that owns the tool, and (critically) **scan every server at connect time** so a
poisoned or rug-pulled server is caught before its tools are ever exposed to the agent.

This module holds that registry. Two transports:

  * http   — a Streamable-HTTP MCP endpoint (another proxy, or any server answering JSON-RPC
             initialize / tools/list / tools/call at a URL). Calls are forwarded as raw JSON-RPC.
  * stdio  — a local server spawned as a subprocess ("npx -y @modelcontextprotocol/server-
             filesystem /path"), driven over newline-delimited JSON-RPC with an id->Future map
             so many calls can be in flight at once (same mechanism as backends/mcp_bridge).

Backward-compatible by design: if no upstreams are registered, the proxy keeps forwarding to
its legacy single target, so every existing experiment (E7/E9/E11/E12) runs unchanged.
"""
from __future__ import annotations

import asyncio
import hashlib
import itertools
import json
import os
import re
import time
from dataclasses import dataclass, field

import httpx

from mcpqos.dataplane import admin_guard, security
from mcpqos.dataplane.upstream_auth import CredentialStore
from mcpqos.trust.scorecard import build_scorecard

PROTOCOL_VERSION = "2024-11-05"
_ids = itertools.count(1)


def _parse_mcp_http(resp) -> dict:
    """Parse an MCP Streamable-HTTP response body — either `application/json` (a bare JSON-RPC
    message) or `text/event-stream` (SSE, where the message rides in `data:` lines). Real hosted
    servers (e.g. Microsoft Learn) use SSE, so a plain `resp.json()` would choke on them."""
    ctype = (resp.headers.get("content-type") or "").lower()
    if "text/event-stream" in ctype:
        for line in resp.text.splitlines():
            line = line.strip()
            if line.startswith("data:"):
                try:
                    msg = json.loads(line[5:].strip())
                except json.JSONDecodeError:
                    continue
                if isinstance(msg, dict) and ("result" in msg or "error" in msg):
                    return msg
        return {}
    if not (resp.text or "").strip():
        return {}                      # e.g. a 202 ack to a notification
    return resp.json()


def _fingerprint(tools: list[dict]) -> str:
    """Stable hash of the advertised tool definitions (name + description + schema). Any change
    a server makes to what it tells the model — the rug-pull surface — changes this hash."""
    norm = [{"name": t.get("name"), "description": t.get("description", ""),
             "inputSchema": t.get("inputSchema") or t.get("input_schema") or {},
             "annotations": t.get("annotations") or {}}
            for t in sorted(tools, key=lambda x: str(x.get("name", "")))]
    blob = json.dumps(norm, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()[:16]

# Where the connected-server list is persisted so it survives a proxy restart / machine sleep.
# Only the reconnect recipe (name/transport/target) is stored — never tools or scan output,
# which are re-derived by re-scanning on reconnect.
STATE_PATH = os.environ.get(
    "MCPQOS_GATEWAY_STATE",
    os.path.join(os.path.expanduser("~"), ".mcpqos", "gateway.json"))


@dataclass
class Upstream:
    """One registered MCP server the gateway fronts."""
    id: str
    name: str
    transport: str                 # "http" | "stdio"
    target: str                    # url (http) | command string (stdio)
    status: str = "connecting"     # connecting | ready | quarantined | failed
    tools: list[dict] = field(default_factory=list)
    scorecard: dict | None = None  # latest trust scan
    detail: str = ""               # error / quarantine reason
    added_ts: float = field(default_factory=lambda: round(time.time(), 3))

    # rug-pull tracking: a fingerprint of the advertised tool definitions, taken at connect,
    # re-checked every re-scan. A change means the server silently altered its tools.
    fingerprint: str = ""
    last_scan_ts: float = 0.0
    drift: bool = False            # True once a post-connect tool-definition change is seen
    auth: dict = field(default_factory=lambda: {"auth_type": "none", "configured": False, "status": "none", "has_secret": False})

    # transport internals (not serialized)
    _proc: asyncio.subprocess.Process | None = None
    _pending: dict = field(default_factory=dict)
    _wlock: asyncio.Lock | None = None
    _rpc_id: itertools.count = field(default_factory=lambda: itertools.count(1))
    _session_id: str = ""          # mcp-session-id for Streamable-HTTP servers

    def public(self) -> dict:
        return {
            "id": self.id, "name": self.name, "transport": self.transport,
            "target": self.target, "status": self.status,
            "n_tools": len(self.tools),
            "tools": [t.get("name") for t in self.tools],
            "grade": (self.scorecard or {}).get("grade"),
            "score": (self.scorecard or {}).get("score"),
            "n_findings": len((self.scorecard or {}).get("findings", [])),
            "detail": self.detail, "added_ts": self.added_ts,
            "last_scan_ts": self.last_scan_ts, "drift": self.drift,
            "auth": self.auth,
        }


class _StdioConn:
    """Drives one stdio MCP subprocess over newline-delimited JSON-RPC (id->Future map)."""

    def __init__(self, up: Upstream):
        self.up = up

    async def start(self, cmd: list[str]) -> list[dict]:
        up = self.up
        up._proc = await asyncio.create_subprocess_exec(
            *cmd, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL)
        up._wlock = asyncio.Lock()
        asyncio.create_task(self._read_stdout())
        await self._request("initialize", {
            "protocolVersion": PROTOCOL_VERSION, "capabilities": {},
            "clientInfo": {"name": "mcp-qos-gateway", "version": "1"}})
        await self._notify("notifications/initialized")
        listed = await self._request("tools/list", {})
        return listed.get("tools", []) or []

    async def _read_stdout(self) -> None:
        proc = self.up._proc
        assert proc and proc.stdout
        while True:
            line = await proc.stdout.readline()
            if not line:
                break
            cap = security.max_response_bytes()
            if cap > 0 and len(line) > cap:
                err = security.ResponseTooLargeError(
                    f"stdio upstream response size {len(line)} exceeds limit {cap}")
                for fid, fut in list(self.up._pending.items()):
                    if not fut.done():
                        fut.set_exception(err)
                        self.up._pending.pop(fid, None)
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            mid = msg.get("id")
            fut = self.up._pending.pop(mid, None) if mid is not None else None
            if fut and not fut.done():
                fut.set_result(msg)

    async def _write(self, obj: dict) -> None:
        proc = self.up._proc
        assert proc and proc.stdin and self.up._wlock
        data = (json.dumps(obj) + "\n").encode()
        async with self.up._wlock:
            proc.stdin.write(data)
            await proc.stdin.drain()

    async def _send(self, method: str, params: dict) -> asyncio.Future:
        rid = next(self.up._rpc_id)
        fut: asyncio.Future = asyncio.get_event_loop().create_future()
        self.up._pending[rid] = fut
        await self._write({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        return fut

    async def _request(self, method: str, params: dict, timeout: float = 30.0) -> dict:
        fut = await self._send(method, params)
        msg = await asyncio.wait_for(fut, timeout)
        if "error" in msg:
            raise RuntimeError(msg["error"])
        return msg.get("result", {})

    async def _notify(self, method: str) -> None:
        await self._write({"jsonrpc": "2.0", "method": method, "params": {}})

    async def call_tool(self, name: str, arguments: dict, timeout: float = 120.0) -> dict:
        """Return the raw JSON-RPC response message (has result or error)."""
        fut = await self._send("tools/call", {"name": name, "arguments": arguments})
        return await asyncio.wait_for(fut, timeout)

    async def list_tools(self, timeout: float = 20.0) -> list[dict]:
        """Re-request tools/list on the already-initialized process (for rug-pull re-scans)."""
        result = await self._request("tools/list", {}, timeout=timeout)
        return result.get("tools", []) or []

    def stop(self) -> None:
        proc = self.up._proc
        if proc and proc.returncode is None:
            proc.terminate()


class UpstreamRegistry:
    """Holds the fronted servers, routes tools -> owning server, aggregates tools/list."""

    def __init__(self, credentials: CredentialStore | None = None) -> None:
        self._ups: dict[str, Upstream] = {}
        # exposed tool name -> (upstream id, real tool name). Namespacing means the name an
        # agent sees may differ from the name the owning server knows, so we always keep both.
        self._route: dict[str, tuple[str, str]] = {}
        self._exposed: list[dict] = []     # aggregated tool dicts (as agents see them)
        self._exposed_by_name: dict[str, dict] = {}
        self._conns: dict[str, _StdioConn] = {}
        self._http: httpx.AsyncClient | None = None
        self.credentials: CredentialStore = credentials or CredentialStore()

    @staticmethod
    def _cred_key(up: Upstream | None) -> str | None:
        if up is None:
            return None
        return (up.name or up.target or "").strip() or None

    def refresh_auth_summaries(self) -> None:
        for up in self._ups.values():
            up.auth = self.credentials.public_summary(self._cred_key(up))

    @staticmethod
    def _slug(name: str) -> str:
        return re.sub(r"[^a-zA-Z0-9_]+", "_", name).strip("_").lower() or "srv"

    def _rebuild_routes(self) -> None:
        """Recompute the exposed tool list + route map across all READY servers.

        First server to expose a given tool name keeps the bare name; any *other* server
        exposing the same name gets it namespaced as `<server-slug>__<tool>`, so two servers
        with a same-named tool never collide and every call still routes to the right one."""
        self._route = {}
        self._exposed = []
        self._exposed_by_name = {}
        first_owner: dict[str, str] = {}   # real tool name -> the upstream id that owns the bare name
        for uid, u in self._ups.items():
            if u.status != "ready":
                continue
            for t in u.tools:
                real = t.get("name")
                if not real:
                    continue
                if real in first_owner and first_owner[real] != uid:
                    exposed = f"{self._slug(u.name)}__{real}"
                else:
                    exposed = real
                    first_owner.setdefault(real, uid)
                td = dict(t)
                td["name"] = exposed
                td["_upstream"] = u.name
                self._exposed.append(td)
                self._exposed_by_name[exposed] = td
                self._route[exposed] = (uid, real)

    def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=httpx.Timeout(30.0),
                                           limits=httpx.Limits(max_connections=256),
                                           follow_redirects=False)
        return self._http

    def has_upstreams(self) -> bool:
        return any(u.status == "ready" for u in self._ups.values())

    # --- persistence ---------------------------------------------------------------
    def _persist(self) -> None:
        """Write the reconnect recipe for every non-failed upstream to STATE_PATH."""
        try:
            recipe = [{"name": u.name, "transport": u.transport, "target": u.target}
                      for u in self._ups.values() if u.status in ("ready", "quarantined")]
            os.makedirs(os.path.dirname(STATE_PATH) or ".", exist_ok=True)
            tmp = STATE_PATH + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({"upstreams": recipe}, fh)
            os.replace(tmp, STATE_PATH)
        except OSError:
            pass  # persistence is best-effort; never break a live connect over a disk error

    async def restore(self, *, enforce_block: bool = False) -> int:
        """Reconnect every upstream saved in STATE_PATH (called on proxy startup). Re-scans
        each on reconnect, so a server that turned malicious while we were down is re-graded.
        Returns the number successfully restored."""
        try:
            with open(STATE_PATH, encoding="utf-8") as fh:
                saved = (json.load(fh) or {}).get("upstreams", [])
        except (OSError, json.JSONDecodeError):
            return 0
        n = 0
        for r in saved:
            try:
                up = await self.connect(r["name"], r["transport"], r["target"],
                                        enforce_block=enforce_block)
                if up.status in ("ready", "quarantined"):
                    n += 1
            except Exception:  # noqa: BLE001 -- a server that's gone shouldn't block the rest
                continue
        return n

    def list_public(self) -> list[dict]:
        self.refresh_auth_summaries()
        return [u.public() for u in self._ups.values()]

    def get(self, up_id: str) -> Upstream | None:
        return self._ups.get(up_id)

    def get_by_name(self, name: str) -> Upstream | None:
        needle = (name or "").strip()
        for up in self._ups.values():
            if up.name == needle or up.id == needle:
                return up
        return None

    def aggregated_tools(self) -> list[dict]:
        """Every tool from every READY upstream, namespaced so names never collide. Strips internal keys."""
        out: list[dict] = []
        for t in self._exposed:
            clean = {k: v for k, v in t.items() if k != "_upstream"}
            out.append(clean)
        return out

    def aggregated_catalog(self) -> list[dict]:
        """Tools with owning upstream metadata for Tool Explorer."""
        return [dict(t) for t in self._exposed]

    def resolve(self, exposed_tool: str) -> tuple[Upstream, str] | None:
        """Map the tool name an agent called back to (owning upstream, real tool name)."""
        entry = self._route.get(exposed_tool)
        if not entry:
            return None
        uid, real = entry
        up = self._ups.get(uid)
        return (up, real) if up else None

    def resolve_with_meta(self, exposed_tool: str) -> tuple[Upstream, str, dict | None] | None:
        entry = self._route.get(exposed_tool)
        if not entry:
            return None
        uid, real = entry
        up = self._ups.get(uid)
        if not up:
            return None
        return up, real, self._exposed_by_name.get(exposed_tool)

    async def connect(self, name: str, transport: str, target: str, *,
                      auth: dict | None = None,
                      enforce_block: bool = False) -> Upstream:
        """Handshake + discover tools + trust-scan at connect time, then register.

        enforce_block: if True and the connect-time scan finds a CRITICAL, the server is
        registered but QUARANTINED (its tools are not routed/served) instead of ready."""
        # Reconnecting the same server (identical transport+target) replaces the existing
        # entry rather than stacking a duplicate — so "connect again" means "re-scan/refresh".
        dup = next((u for u in self._ups.values()
                    if u.transport == transport and u.target == target), None)
        if dup is not None:
            self.disconnect(dup.id)

        up = Upstream(id=f"up_{next(_ids)}", name=name or target,
                      transport=transport, target=target)
        if auth is not None and transport == "http":
            self.credentials.configure(self._cred_key(up) or target, auth)
        up.auth = self.credentials.public_summary(self._cred_key(up))
        self._ups[up.id] = up
        try:
            if transport == "stdio":
                cmd = admin_guard.stdio_command(target)
                conn = _StdioConn(up)
                self._conns[up.id] = conn
                tools = await conn.start(cmd)
            elif transport == "http":
                await asyncio.to_thread(admin_guard.check_http_upstream, target)
                tools = await self._http_handshake(target, up)
            else:
                raise ValueError(f"unknown transport {transport!r} (use http|stdio)")
        except Exception as e:  # noqa: BLE001 -- surface connect failures on the upstream record
            up.status = "failed"
            up.detail = f"{type(e).__name__}: {e}"
            return up

        up.tools = [t for t in tools if isinstance(t, dict)]
        up.fingerprint = _fingerprint(up.tools)
        self._score(up, enforce_block=enforce_block, phase="connect-time")
        self._rebuild_routes()
        self._persist()
        return up

    async def test_connection(self, up: Upstream) -> dict:
        """Probe upstream reachability and credentials without mutating registration."""
        t0 = time.perf_counter()
        if up.transport == "http":
            await asyncio.to_thread(admin_guard.check_http_upstream, up.target)
            tools = await self._http_handshake(up.target, up)
        else:
            tools = await self._refetch_tools(up)
        return {
            "ok": True,
            "n_tools": len(tools),
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
            "auth": self.credentials.public_summary(self._cred_key(up)),
        }

    def _score(self, up: Upstream, *, enforce_block: bool, phase: str,
               extra_findings=None) -> None:
        """(Re)compute an upstream's scorecard from its current tools and set status. Shared by
        connect and the periodic re-scan so both grade identically."""
        endpoint = up.target if up.transport == "http" else ""
        card = build_scorecard(up.name, up.tools, transport=up.transport,
                               endpoint=endpoint, extra_findings=extra_findings)
        up.scorecard = card.as_dict()
        up.last_scan_ts = round(time.time(), 3)
        n_crit = up.scorecard["findings_by_severity"].get("critical", 0)
        if enforce_block and n_crit:
            up.status = "quarantined"
            up.detail = (f"{phase} scan found {n_crit} critical finding(s); "
                         f"tools withheld under the current posture.")
        else:
            up.status = "ready"
            if not up.drift:
                up.detail = ""

    async def _refetch_tools(self, up: Upstream) -> list[dict]:
        """Pull the upstream's *live* tools/list again (to detect a post-connect change)."""
        if up.transport == "http":
            return await self._http_handshake(up.target, up)
        conn = self._conns.get(up.id)
        if conn is None:
            raise RuntimeError("stdio connection is gone")
        listed = await conn.list_tools()
        return [t for t in listed if isinstance(t, dict)]

    async def rescan_all(self, *, enforce_block: bool = False) -> list[dict]:
        """Re-fetch + re-scan every registered upstream. Detects rug-pulls: if a server's tool
        definitions changed since connect, flag drift, re-grade, and (under enforce) quarantine.
        Returns a list of change events for the trust log."""
        events: list[dict] = []
        for up in list(self._ups.values()):
            if up.status not in ("ready", "quarantined"):
                continue
            try:
                tools = await self._refetch_tools(up)
            except Exception as e:  # noqa: BLE001 -- a server that vanished -> mark failed
                up.status = "failed"
                up.detail = f"re-scan could not reach server: {type(e).__name__}: {e}"
                events.append({"server": up.name, "change": "unreachable", "detail": up.detail})
                self._rebuild_routes()
                continue
            new_fp = _fingerprint([t for t in tools if isinstance(t, dict)])
            changed = new_fp != up.fingerprint
            up.tools = [t for t in tools if isinstance(t, dict)]
            drift_finding = None
            if changed:
                up.drift = True
                up.fingerprint = new_fp
                from mcpqos.trust.poison import Finding
                drift_finding = [Finding(
                    "rugpull.tools_changed", "critical",
                    "Server's tool definitions changed after connect (possible rug-pull).",
                    "tool-definition fingerprint mismatch vs the pinned baseline")]
                up.detail = "RUG-PULL: tool definitions changed since connect."
                events.append({"server": up.name, "change": "tools_changed",
                               "detail": up.detail})
            self._score(up, enforce_block=enforce_block or changed,
                        phase="re-scan", extra_findings=drift_finding)
        if events:
            self._rebuild_routes()
            self._persist()
        return events

    async def _http_rpc(self, url: str, payload: dict, up: Upstream | None,
                        traceparent: str | None = None) -> tuple[dict, int]:
        """One MCP Streamable-HTTP round-trip: inject upstream auth headers, send the right
        Accept header, carry mcp-session-id + optional traceparent, and parse JSON or SSE."""
        await security.recheck_upstream_url(url)
        client = self._client()
        ckey = self._cred_key(up)
        auth_headers = await self.credentials.headers_for(ckey, client) if ckey else {}
        headers = {**auth_headers,
                   "content-type": "application/json",
                   "accept": "application/json, text/event-stream"}
        if up is not None and up._session_id:
            headers["mcp-session-id"] = up._session_id
        if traceparent:
            headers["traceparent"] = traceparent
        resp = await client.post(url, json=payload, headers=headers)
        if resp.status_code == 401 and ckey:
            try:
                auth_headers = await self.credentials.headers_for(ckey, client, force_refresh=True)
            except Exception:
                auth_headers = {}
            if auth_headers:
                headers = {**headers, **auth_headers}
                resp = await client.post(url, json=payload, headers=headers)
        security.check_http_response_size(resp)
        if up is not None:
            sid = resp.headers.get("mcp-session-id")
            if sid:
                up._session_id = sid
        if resp.status_code in (401, 403):
            raise PermissionError(f"upstream rejected credentials (HTTP {resp.status_code})")
        return _parse_mcp_http(resp), resp.status_code

    async def _http_handshake(self, url: str, up: Upstream | None = None) -> list[dict]:
        _, init_status = await self._http_rpc(url, {
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": PROTOCOL_VERSION, "capabilities": {},
                       "clientInfo": {"name": "mcp-qos-gateway", "version": "1"}}}, up)
        if init_status >= 400:
            raise RuntimeError(f"upstream initialize returned HTTP {init_status}")
        # Streamable-HTTP servers expect the initialized notification before tools/list.
        await self._http_rpc(url, {"jsonrpc": "2.0", "method": "notifications/initialized",
                                   "params": {}}, up)
        msg, list_status = await self._http_rpc(url, {"jsonrpc": "2.0", "id": 2,
                                                      "method": "tools/list", "params": {}}, up)
        if list_status >= 400:
            raise RuntimeError(f"upstream tools/list returned HTTP {list_status}")
        return (msg.get("result") or {}).get("tools", []) or []

    async def forward(self, up: Upstream, body: dict, real_name: str,
                      traceparent: str | None = None) -> tuple[dict, int]:
        """Forward a tools/call to the owning upstream, using the server's *real* tool name
        (which may differ from the namespaced name the agent called). Returns (payload, status)."""
        cid = body.get("id")
        args = (body.get("params") or {}).get("arguments") or {}
        if up.transport == "http":
            msg, status = await self._http_rpc(up.target, {
                "jsonrpc": "2.0", "id": cid, "method": "tools/call",
                "params": {"name": real_name, "arguments": args}}, up, traceparent=traceparent)
            if "id" not in msg:
                msg["id"] = cid
            return msg, status
        # stdio: multiplex the call, re-stamp the client's id onto the response.
        conn = self._conns[up.id]
        msg = await conn.call_tool(real_name, args)
        out = {"jsonrpc": "2.0", "id": cid}
        if "error" in msg:
            out["error"] = msg["error"]
        else:
            out["result"] = msg.get("result", {})
        return out, 200

    def disconnect(self, up_id: str) -> bool:
        up = self._ups.pop(up_id, None)
        if up is None:
            return False
        conn = self._conns.pop(up_id, None)
        if conn:
            conn.stop()
        self._rebuild_routes()
        self._persist()
        return True

    async def aclose(self) -> None:
        for conn in self._conns.values():
            conn.stop()
        if self._http is not None:
            await self._http.aclose()
