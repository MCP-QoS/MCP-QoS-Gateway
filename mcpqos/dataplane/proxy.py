"""
MCP-QoS proxy (data-plane) — Phase 4 (runtime-controllable enforcement).

Transparent JSON-RPC proxy in front of unmodified stateless MCP servers. Two modes,
so the evaluation can A/B the *same* workload:

    qos_enabled=0  (baseline)  -> pass-through FIFO: classify + measure + forward
    qos_enabled=1  (qos)       -> classify -> [token bucket] -> WFQ + per-backend
                                  admission (CN2) -> forward -> release

Phase 4 makes the enforcement configuration RUNTIME-MUTABLE: the QoS Placement
Controller (control/qpc_controller.py) reads a rolling telemetry window from
GET /control/state and actuates {qos_enabled, WFQ weights, per-backend admission
capacities} through POST /control/config every control interval. The data plane only
enforces; the placement decision lives in the control plane.

Per-component timings (incl. real WFQ queue wait) are recorded for the decomposition
(CN5) and the estimator (C-D).

Run:
    uvicorn dataplane.proxy:app --host 0.0.0.0 --port 8000
Env (initial values; the controller can change the first two at runtime):
    QOS_ENABLED            0|1 (default 0)
    TOKEN_BUCKET_ENABLED   0|1 (default 0)
    MCP_SERVER_URL         target MCP server (default http://127.0.0.1:8001/mcp)
    MCP_TRACE_PATH         trace output (default results/scratch/proxy_trace.jsonl)
    MCPQOS_ALLOWED_ORIGINS comma-separated extra browser Origins allowed on /mcp

Protocol: DUAL-ERA (dataplane/mcp_protocol.py). Requests declaring the 2026-07-28 revision
(per-request `_meta` + `MCP-Protocol-Version`) are validated and served statelessly; the
legacy `initialize`/session path — and the header-less `tools/call` every experiment's load
generator sends — is unchanged. The QoS algorithm (classify -> WFQ -> admission) is shared and
identical for both eras.
"""
from __future__ import annotations

import asyncio
import base64
import dataclasses
import hashlib
import html
import json
import os
import re
import secrets
import time
import uuid
from collections import deque
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from mcpqos import __version__
from mcpqos.dataplane import (
    admin_guard, alerts, classifier, mcp_protocol, otel,
    policies, scheduler, security, storage, tasks,
)
from mcpqos.dataplane.agent_registry import AgentRegistry
from mcpqos.dataplane.assignments import AssignmentStore
from mcpqos.dataplane.decomposer import Sample, TraceWriter
from mcpqos.dataplane.scheduler import WFQAdmission
from mcpqos.dataplane.token_bucket import TokenBucket
from mcpqos.dataplane.upstreams import UpstreamRegistry

MCP_SERVER_URL = os.environ.get("MCP_SERVER_URL", "http://127.0.0.1:8001/mcp")
TOKEN_BUCKET_ENABLED = os.environ.get("TOKEN_BUCKET_ENABLED", "0") == "1"

# Trust & safety layer (trust/). Opt-in: when off, this module behaves exactly as before
# and none of the QoS experiments are affected. When on, the proxy scans advertised tools
# on tools/list and risk-gates every tools/call. See trust/gate.py.
TRUST_ENABLED = os.environ.get("TRUST_ENABLED", "0") == "1"
PROTOCOL_VERSION = os.environ.get("MCP_PROTOCOL_VERSION", "2024-11-05")  # legacy initialize reply

# Browser Origins allowed beyond localhost (DNS-rebinding guard on /mcp).
_ALLOWED_ORIGINS = {o.strip() for o in os.environ.get("MCPQOS_ALLOWED_ORIGINS", "").split(",") if o.strip()}

# Periodic rug-pull re-scan: how often (seconds) to re-fetch + re-scan registered upstreams
# for silent tool-definition changes. 0 disables the loop (default 300s = every 5 min).
RESCAN_INTERVAL_S = float(os.environ.get("GATEWAY_RESCAN_S", "300"))

# Rolling log of trust decisions for /trust/state (kept small; observability only).
_trust_log: deque[dict] = deque(maxlen=2000)

_qos_enabled = os.environ.get("QOS_ENABLED", "0") == "1"
_client: httpx.AsyncClient | None = None
_trace: TraceWriter | None = None
_sched = WFQAdmission()
_bucket = TokenBucket()
_tasks = tasks.TaskStore()   # Tasks extension; policy-neutral (MCPQOS_TASKS=off|always)

# Rolling telemetry window for the control plane: (wall_ts_s, tier, backend_id,
# total_ms, queue_ms, exec_ms, server_exec_ms, ok). deque append is O(1)/thread-safe
# under the GIL; /control/state aggregates the last `window_s` seconds on demand.
_window: deque[tuple] = deque(maxlen=50_000)

# The same calls with their tool, agent and upstream, for the console's Live Traces view
# (`/control/calls`). Separate from `_window` so the controller's telemetry shape is unchanged.
_calls: deque[dict] = deque(maxlen=2_000)
# Changes made through /control/config (by the QPC controller, the CLI or the console).
_config_events: deque[dict] = deque(maxlen=500)
_STARTED_TS = time.time()

# Multi-server gateway: real MCP servers registered at runtime (empty => legacy single-target
# forwarding to MCP_SERVER_URL, so every experiment keeps working unchanged).
_registry = UpstreamRegistry()
_policies = policies.PolicyStore()
_agents = AgentRegistry()
_alerts = alerts.AlertEngine()
_otel = otel.OtlpExporter()
_history = storage.HistoryStore()

# Agent connections seen (one entry per distinct client+version), with first/last-seen and a
# handshake count. Persisted to disk so the "connected agents" list survives a proxy restart /
# machine sleep — unlike a purely in-memory log, which the earlier build lost on every restart.
SESSIONS_PATH = os.environ.get(
    "MCPQOS_SESSIONS_PATH",
    os.path.join(os.path.expanduser("~"), ".mcpqos", "sessions.json"))
_sessions: dict[str, dict] = {}
_last_session_save: float = 0.0

# Agent → tool assignments (authorization + tier binding). See dataplane/assignments.py.
# No-op until an operator adds bindings / flips enforce, so existing experiments are unaffected.
_assignments = AssignmentStore()

# Streamable-HTTP session-id → agent name, populated at `initialize`. Lets a stateless
# tools/call be attributed back to the connecting client (which only names itself in the
# handshake) so the assignment table can be applied per agent. Bounded so it can't grow forever.
_agent_by_session: dict[str, str] = {}


def _caller_agent(headers: dict, ctx: mcp_protocol.MCPRequestContext | None = None,
                  auth_agent: str | None = None) -> str:
    """Agent label for this call. When Stage 3 agent authentication is enabled
    (MCPQOS_AGENT_TOKENS / MCPQOS_AGENT_SIGNING_KEY), `auth_agent` is verified from the
    token and cannot be spoofed. Otherwise falls back to self-reported `X-Agent-Name`,
    `_meta.clientInfo.name`, or legacy `mcp-session-id`."""
    if auth_agent:
        return auth_agent
    name = (headers.get("x-agent-name") or headers.get("X-Agent-Name") or "").strip()
    if name:
        return name
    if ctx is not None and ctx.modern:
        return ctx.reported_client_name or "unknown"
    sid = headers.get("mcp-session-id") or headers.get("Mcp-Session-Id") or ""
    return _agent_by_session.get(sid, "unknown")


def _claimed_agent_name(headers: dict, body) -> str | None:
    """Extract the client's self-reported agent name from headers or JSON-RPC params."""
    name = (headers.get("x-agent-name") or headers.get("X-Agent-Name") or "").strip()
    if name:
        return name
    if not isinstance(body, dict):
        return None
    params = body.get("params") or {}
    if not isinstance(params, dict):
        return None
    if body.get("method") == "initialize":
        info = params.get("clientInfo") or {}
        if isinstance(info, dict):
            return (info.get("name") or "").strip() or None
    meta = params.get("_meta") or {}
    if isinstance(meta, dict):
        # 2026-07-28 clients send it under the namespaced key; older ones under `clientInfo`.
        # Both must be checked, or a caller could claim a protected agent's name unverified.
        for key in (mcp_protocol.META_CLIENT_INFO, "clientInfo"):
            info = meta.get(key) or {}
            name = info.get("name") if isinstance(info, dict) else None
            if isinstance(name, str) and name.strip():
                return name.strip()
    return None


def _load_sessions() -> None:
    try:
        with open(SESSIONS_PATH, encoding="utf-8") as fh:
            for s in (json.load(fh) or {}).get("agents", []):
                key = f"{s.get('client')}@{s.get('version')}"
                _sessions[key] = s
    except (OSError, json.JSONDecodeError):
        pass


def _save_sessions() -> None:
    try:
        os.makedirs(os.path.dirname(SESSIONS_PATH) or ".", exist_ok=True)
        tmp = SESSIONS_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"agents": list(_sessions.values())}, fh)
        os.replace(tmp, SESSIONS_PATH)
    except OSError:
        pass


def _record_session(client: str, version: str, tier: str, *,
                    verified: bool = False, protocol_version: str | None = None,
                    force_save: bool = True) -> None:
    global _last_session_save
    key = f"{client}@{version}"
    now = round(time.time(), 3)
    s = _sessions.get(key)
    is_new = s is None
    if s is None:
        _sessions[key] = {"client": client, "version": version, "tier": tier,
                          "verified": verified, "protocol_version": protocol_version,
                          "ts": now, "first_seen": now, "last_seen": now, "count": 1}
    else:
        s["last_seen"] = now
        s["ts"] = now
        s["tier"] = tier
        s["verified"] = bool(verified or s.get("verified"))
        if protocol_version:
            s["protocol_version"] = protocol_version
        s["count"] = int(s.get("count", 1)) + 1
    if force_save or is_new or (now - _last_session_save >= 15.0):
        _last_session_save = now
        _save_sessions()


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _client, _trace
    _client = httpx.AsyncClient(timeout=httpx.Timeout(30.0),
                                limits=httpx.Limits(max_connections=512),
                                follow_redirects=False)
    _trace = TraceWriter()
    _load_sessions()  # restore the "connected agents" list from disk
    _assignments.load()  # restore agent→tool tier bindings from disk
    _policies.load()
    _agents.load()
    _alerts.load()
    _registry.credentials.load()
    for bid, cap in _policies.configured_caps().items():
        await _sched.set_capacity(bid, cap)
    if _history.enabled and not _calls:
        for row in reversed(_history.load_recent(limit=2000)):
            _calls.append(row)
    # Restore previously-connected gateway upstreams so a restart / machine sleep doesn't wipe
    # them. Each is re-scanned on reconnect. Runs in the background so startup isn't blocked by
    # a slow/absent server. Enforce quarantine on restore under a guard/strict posture.
    from mcpqos.trust.policy import current_mode

    async def _restore():
        try:
            n = await _registry.restore(enforce_block=current_mode() in ("guard", "strict"))
            if n:
                _trust_log.append({"ts": time.time(), "event": "gateway_restore", "restored": n})
        except Exception:  # noqa: BLE001 -- never let restore crash startup
            pass

    async def _rescan_loop():
        """Periodically re-fetch + re-scan every registered upstream to catch rug-pulls (a
        server that silently changes its tool definitions after connect). Interval is
        GATEWAY_RESCAN_S seconds (0 disables)."""
        if RESCAN_INTERVAL_S <= 0:
            return
        while True:
            await asyncio.sleep(RESCAN_INTERVAL_S)
            try:
                events = await _registry.rescan_all(
                    enforce_block=current_mode() in ("guard", "strict"))
                for ev in events:
                    _trust_log.append({"ts": time.time(), "event": "rescan", **ev})
            except Exception:  # noqa: BLE001 -- a bad re-scan must not kill the loop
                continue

    async def _observability_loop():
        while True:
            await asyncio.sleep(5.0)
            try:
                if _otel.enabled:
                    await _otel.flush_once()
                _, newly = _alerts.evaluate(
                    window_rows=list(_window),
                    gates=_sched.snapshot(),
                    upstreams=_registry.list_public(),
                )
                if newly:
                    await _alerts.notify_webhook(newly)
            except Exception:  # noqa: BLE001
                continue

    restore_task = asyncio.create_task(_restore())
    rescan_task = asyncio.create_task(_rescan_loop())
    obs_task = asyncio.create_task(_observability_loop())
    admin_srv = None
    admin_task = None
    admin_port = security.admin_port()
    if admin_port > 0:
        import uvicorn
        cfg = uvicorn.Config(admin_app, host="127.0.0.1", port=admin_port,
                             log_level="warning", access_log=False)
        admin_srv = uvicorn.Server(cfg)
        admin_srv.install_signal_handlers = lambda: None
        admin_task = asyncio.create_task(admin_srv.serve())
    try:
        yield
    finally:
        for t in (restore_task, rescan_task, obs_task):
            t.cancel()
        if admin_srv is not None:
            admin_srv.should_exit = True
        if admin_task is not None:
            try:
                await asyncio.wait_for(admin_task, timeout=3.0)
            except Exception:  # noqa: BLE001
                admin_task.cancel()
        if _client is not None:
            await _client.aclose()
        if _trace is not None:
            _trace.close()
        await _otel.aclose()
        _history.close()
        await _tasks.aclose()
        await _registry.aclose()


app = FastAPI(title="mcp-qos-proxy", version=__version__, lifespan=lifespan)  # single version source
admin_app = FastAPI(title="mcp-qos-admin", version=__version__)


@app.middleware("http")
async def _split_listener_guard(request: Request, call_next):
    if security.admin_port() > 0 and (
        request.url.path.startswith("/control")
        or request.url.path == "/trust/state"
        or request.url.path == "/ui"
        or request.url.path.startswith("/ui/")
    ):
        return JSONResponse(
            {"error": "management API and console are served on the separate loopback listener"},
            status_code=404,
        )
    return await call_next(request)


def _require_admin(request: Request) -> None:
    """Gate for the management routes (see dataplane/admin_guard.py for the policy)."""
    refusal = admin_guard.check(request.client.host if request.client else None, request.headers)
    if refusal is not None:
        raise HTTPException(status_code=refusal[0], detail=refusal[1])


_ADMIN = [Depends(_require_admin)]


@app.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok", "target": MCP_SERVER_URL,
            "qos_enabled": _qos_enabled, "token_bucket": TOKEN_BUCKET_ENABLED,
            "trust_enabled": TRUST_ENABLED,
            "protocol_versions": {"modern": list(mcp_protocol.MODERN_VERSIONS),
                                  "legacy": list(mcp_protocol.LEGACY_VERSIONS)}}


@app.get("/trust/state", dependencies=_ADMIN)
async def trust_state(limit: int = 100) -> dict:
    """Recent trust decisions (risk-gated calls + tools/list scan summaries). Observability
    only; empty unless TRUST_ENABLED. Powers the Lab security view and `mcpqos scan` context."""
    from mcpqos.trust.policy import current_mode
    rows = list(_trust_log)[-limit:]
    blocked = sum(1 for r in rows if r.get("action") == "block")
    reviewed = sum(1 for r in rows if r.get("action") == "review")
    return {"trust_enabled": TRUST_ENABLED, "mode": current_mode(),
            "n": len(rows), "blocked": blocked, "reviewed": reviewed, "recent": rows}


# --------------------------------------------------------------- gateway (multi-server)
@app.get("/control/upstreams", dependencies=_ADMIN)
async def list_upstreams() -> dict:
    """Registered MCP servers the gateway fronts (name, transport, status, grade, tools)."""
    return {"upstreams": _registry.list_public(),
            "legacy_target": MCP_SERVER_URL if (MCP_SERVER_URL and not _registry.has_upstreams()) else None}


@app.post("/control/upstreams", dependencies=_ADMIN)
async def connect_upstream(request: Request) -> JSONResponse:
    """Connect a real MCP server at runtime: handshake -> discover tools -> trust-scan ->
    register. Body: {name?, transport: 'http'|'stdio', target, auth?}. Under a 'guard'/'strict'
    posture a server whose connect-time scan finds a CRITICAL is quarantined (tools withheld)."""
    from mcpqos.trust.policy import current_mode
    body = await request.json()
    transport = (body.get("transport") or "http").strip()
    target = (body.get("target") or "").strip()
    name = (body.get("name") or target).strip()
    auth = body.get("auth") if isinstance(body.get("auth"), dict) else None
    if not target:
        return JSONResponse({"error": "target is required"}, status_code=400)
    enforce = current_mode() in ("guard", "strict")
    try:
        up = await _registry.connect(name, transport, target, auth=auth, enforce_block=enforce)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    _trust_log.append({"ts": time.time(), "event": "upstream_connect", "server": up.name,
                       "transport": transport, "status": up.status,
                       "grade": (up.scorecard or {}).get("grade"),
                       "n_tools": len(up.tools), "detail": up.detail})
    code = 200 if up.status in ("ready", "quarantined") else 502
    return JSONResponse({"upstream": up.public(), "scorecard": up.scorecard}, status_code=code)


@app.post("/control/upstreams/{up_id}/auth", dependencies=_ADMIN)
async def configure_upstream_auth(up_id: str, request: Request) -> JSONResponse:
    """Configure or rotate upstream credentials (`none|bearer|headers|oauth2`)."""
    up = _registry.get(up_id) or _registry.get_by_name(up_id)
    if up is None:
        return JSONResponse({"error": "no such upstream"}, status_code=404)
    body = await request.json()
    ckey = _registry._cred_key(up) or up.target
    try:
        summary = _registry.credentials.configure(ckey, body)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    up.auth = summary
    _trust_log.append({"ts": time.time(), "event": "upstream_auth_updated",
                       "server": up.name, "auth_type": summary.get("auth_type")})
    return JSONResponse({"upstream": up.public(), "auth": summary})


@app.post("/control/upstreams/{up_id}/test", dependencies=_ADMIN)
async def test_upstream_connection(up_id: str) -> JSONResponse:
    """Verify upstream reachability and current credentials without disconnecting."""
    up = _registry.get(up_id) or _registry.get_by_name(up_id)
    if up is None:
        return JSONResponse({"error": "no such upstream"}, status_code=404)
    try:
        res = await _registry.test_connection(up)
        return JSONResponse(res)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"ok": False, "error": f"{type(e).__name__}: {e}"}, status_code=502)


@app.post("/control/upstreams/{up_id}/oauth/start", dependencies=_ADMIN)
async def start_upstream_oauth(up_id: str, request: Request) -> JSONResponse:
    """Start OAuth 2.0 Authorization Code + PKCE for a registered HTTP upstream."""
    up = _registry.get(up_id) or _registry.get_by_name(up_id)
    if up is None:
        return JSONResponse({"error": "no such upstream"}, status_code=404)
    if up.transport != "http":
        return JSONResponse({"error": "OAuth is only supported for HTTP upstreams"}, status_code=400)
    body = await request.json() if (await request.body()) else {}
    redirect_uri = (body.get("redirect_uri") or "").strip() if isinstance(body, dict) else ""
    if not redirect_uri:
        redirect_uri = str(request.base_url).rstrip("/") + "/ui/oauth/callback"
    ckey = _registry._cred_key(up) or up.target
    try:
        res = await _registry.credentials.start_oauth_pkce(
            ckey, up.target, redirect_uri, _registry._client()
        )
        return JSONResponse(res)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": str(e)}, status_code=400)


def _oauth_page(title: str, detail: str, status_code: int, *, notify_opener: bool = False) -> HTMLResponse:
    """Callback page. This route needs no login, so every value from the query string or an
    exception is HTML-escaped, and a strict CSP allows only the one inline script (by nonce)."""
    nonce = secrets.token_urlsafe(16)
    script = ""
    if notify_opener:
        script = (f"<script nonce='{nonce}'>if(window.opener){{window.opener.postMessage("
                  "{type:'mcpqos-oauth-complete'},window.location.origin);}</script>")
    body = ("<!DOCTYPE html><html><head><meta charset='utf-8'><title>MCP-QoS</title></head>"
            "<body style='font-family:sans-serif;padding:32px'>"
            f"<h2>{html.escape(title)}</h2><p>{html.escape(detail)}</p>{script}</body></html>")
    csp = (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; "
           "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
    return HTMLResponse(body, status_code=status_code,
                        headers={**_UI_HEADERS, "Content-Security-Policy": csp, "Cache-Control": "no-store"})


@app.get("/ui/oauth/callback", include_in_schema=False)
async def oauth_callback(state: str = "", code: str = "", error: str = "") -> HTMLResponse:
    """OAuth 2.0 PKCE callback URL; authenticates via high-entropy state token."""
    if error:
        return _oauth_page("OAuth authorization failed", error, 400)
    if not state or not code:
        return _oauth_page("OAuth authorization failed", "Missing state or authorization code.", 400)
    try:
        done = await _registry.credentials.complete_oauth_callback(state, code, _registry._client())
        _registry.refresh_auth_summaries()
        _trust_log.append({"ts": time.time(), "event": "upstream_oauth_authorized",
                           "server": done["key"]})
        return _oauth_page("MCP-QoS: Upstream Authorized",
                           "Credentials are stored on the gateway. You can close this window "
                           "and return to the console.", 200, notify_opener=True)
    except Exception as e:  # noqa: BLE001
        return _oauth_page("OAuth callback failed", str(e), 400)


@app.post("/control/oauth/exchange", dependencies=_ADMIN)
async def oauth_exchange(request: Request) -> JSONResponse:
    """Programmatic OAuth code exchange endpoint for authenticated admin tools."""
    body = await request.json()
    try:
        res = await _registry.credentials.complete_oauth_callback(
            str(body.get("state") or ""), str(body.get("code") or ""), _registry._client()
        )
        _registry.refresh_auth_summaries()
        return JSONResponse(res)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": str(e)}, status_code=400)


@app.post("/control/upstreams/disconnect", dependencies=_ADMIN)
async def disconnect_upstream(request: Request) -> dict:
    body = await request.json()
    ok = _registry.disconnect((body.get("id") or "").strip())
    return {"disconnected": ok, "upstreams": _registry.list_public()}


@app.get("/control/upstreams/{up_id}", dependencies=_ADMIN)
async def get_upstream(up_id: str) -> JSONResponse:
    """One registered server with its full trust scorecard (every finding, by severity)."""
    up = _registry.get(up_id)
    if up is None:
        return JSONResponse({"error": "no such upstream"}, status_code=404)
    return JSONResponse({"upstream": up.public(), "scorecard": up.scorecard})


@app.post("/control/rescan", dependencies=_ADMIN)
async def rescan_upstreams() -> dict:
    """Re-fetch + re-scan every registered upstream now (manual rug-pull check). Returns any
    change events (e.g. tool-definition drift) plus the refreshed upstream list."""
    from mcpqos.trust.policy import current_mode
    events = await _registry.rescan_all(enforce_block=current_mode() in ("guard", "strict"))
    for ev in events:
        _trust_log.append({"ts": time.time(), "event": "rescan", **ev})
    return {"events": events, "upstreams": _registry.list_public()}


@app.get("/control/sessions", dependencies=_ADMIN)
async def list_sessions() -> dict:
    """Agent connections seen (one per distinct client+version), newest handshake first.
    Persisted across restarts, with first/last-seen and a handshake count per agent."""
    rows = sorted(_sessions.values(), key=lambda s: s.get("last_seen", 0), reverse=True)
    return {"n": len(rows), "recent": rows[:100]}


@app.get("/control/assignments", dependencies=_ADMIN)
async def get_assignments() -> dict:
    """The assignment table plus the live 'universe' the UI needs to build the matrix: known
    agents (from handshakes seen) and the tools each fronted upstream exposes."""
    agents = sorted({s.get("client") for s in _sessions.values() if s.get("client")})
    servers = [{"server": up["name"], "tools": up.get("tools", [])}
               for up in _registry.list_public()]
    tools = sorted({t for s in servers for t in s["tools"]})
    return {**_assignments.snapshot(), "agents": agents, "tools": tools, "servers": servers}


@app.post("/control/assignments", dependencies=_ADMIN)
async def set_assignment(request: Request) -> JSONResponse:
    """Upsert (or clear) one agent→tool tier binding. Body: {agent, tool, tier|null}."""
    body = await request.json()
    try:
        _assignments.set_binding(
            (body.get("agent") or "").strip(), (body.get("tool") or "").strip(),
            (body.get("tier") or None))
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    _trust_log.append({"ts": time.time(), "event": "assignment_set",
                       "agent": body.get("agent"), "tool": body.get("tool"),
                       "tier": body.get("tier")})
    return JSONResponse(await get_assignments())


@app.post("/control/assignments/config", dependencies=_ADMIN)
async def set_assignment_config(request: Request) -> JSONResponse:
    """Set assignment-wide config. Body: {enforce?: bool, agent_defaults?: {agent: tier}}."""
    body = await request.json()
    _assignments.set_config(
        enforce=body.get("enforce"),
        agent_defaults=body.get("agent_defaults"))
    _trust_log.append({"ts": time.time(), "event": "assignment_config",
                       "enforce": body.get("enforce")})
    return JSONResponse(await get_assignments())


def _quantile(sorted_xs: list[float], q: float) -> float:
    if not sorted_xs:
        return 0.0
    idx = min(len(sorted_xs) - 1, int(round(q * (len(sorted_xs) - 1))))
    return sorted_xs[idx]


@app.get("/control/state", dependencies=_ADMIN)
async def control_state(window_s: float = 5.0) -> dict:
    """Telemetry for the QPC: current config + aggregates over the last window_s seconds."""
    cutoff = time.time() - window_s
    rows = [r for r in list(_window) if r[0] >= cutoff]

    per_tier: dict[str, dict] = {}
    per_backend: dict[str, dict] = {}
    mix: dict[str, dict[str, int]] = {}  # tier -> backend -> count
    sojourn: dict[str, dict[str, float]] = {}  # tier -> backend -> summed total latency
    for _, tier, backend, total, queue, execm, server, ok in rows:
        per_tier.setdefault(tier, {"total": [], "queue": [], "ok": 0, "n": 0})
        per_backend.setdefault(backend, {"server": [], "exec": [], "queue": [], "n": 0})
        t, b = per_tier[tier], per_backend[backend]
        t["total"].append(total); t["queue"].append(queue); t["n"] += 1; t["ok"] += int(ok)
        b["server"].append(server); b["exec"].append(execm); b["queue"].append(queue); b["n"] += 1
        mix.setdefault(tier, {}).setdefault(backend, 0)
        mix[tier][backend] += 1
        by = sojourn.setdefault(tier, {})
        by[backend] = by.get(backend, 0.0) + total

    tiers_out = {}
    for tier, t in per_tier.items():
        xs = sorted(t["total"])
        tiers_out[tier] = {
            "n": t["n"], "rate_rps": round(t["n"] / window_s, 3),
            "ok_frac": round(t["ok"] / t["n"], 4) if t["n"] else 1.0,
            "mean_ms": round(sum(t["total"]) / t["n"], 3) if t["n"] else 0.0,
            "p50_ms": round(_quantile(xs, 0.50), 3), "p95_ms": round(_quantile(xs, 0.95), 3),
            "p99_ms": round(_quantile(xs, 0.99), 3),
            "mean_queue_ms": round(sum(t["queue"]) / t["n"], 3) if t["n"] else 0.0,
        }
    backends_out = {}
    for backend, b in per_backend.items():
        xs = sorted(b["server"])
        backends_out[backend] = {
            "n": b["n"], "rate_rps": round(b["n"] / window_s, 3),
            "mean_server_ms": round(sum(b["server"]) / b["n"], 3) if b["n"] else 0.0,
            "p10_server_ms": round(_quantile(xs, 0.10), 3),
            "min_server_ms": round(xs[0], 3) if xs else 0.0,
            "mean_exec_ms": round(sum(b["exec"]) / b["n"], 3) if b["n"] else 0.0,
            "mean_queue_ms": round(sum(b["queue"]) / b["n"], 3) if b["n"] else 0.0,
        }
    return {
        "config": {"qos_enabled": _qos_enabled, "weights": dict(scheduler.WEIGHTS),
                   "gates": _sched.snapshot()},
        "window_s": window_s, "per_tier": tiers_out, "per_backend": backends_out,
        "mix": mix,
        "tier_backend_ms": {t: {b: round(v / mix[t][b], 3) for b, v in m.items()} for t, m in sojourn.items()},
    }


@app.post("/control/config", dependencies=_ADMIN)
async def control_config(request: Request) -> dict:
    """QPC actuator endpoint: set any of {qos_enabled, weights, caps} atomically enough
    for a control loop (each field applies immediately; requests in flight are unaffected)."""
    global _qos_enabled
    body = await request.json()
    if "qos_enabled" in body:
        _qos_enabled = bool(body["qos_enabled"])
    if "weights" in body:
        scheduler.set_weights({k: float(v) for k, v in body["weights"].items()})
    if "caps" in body:
        for backend_id, cap in body["caps"].items():
            await _sched.set_capacity(backend_id, int(cap))
    change = {k: body[k] for k in ("qos_enabled", "weights", "caps") if k in body}
    if change:
        now = time.time()
        last = _config_events[-1] if _config_events else None
        same_keys = last is not None and {k: last.get(k) for k in ("qos_enabled", "weights", "caps") if k in last} == change
        if same_keys:
            last["ts"] = now
            last["last_ts"] = now
            last["repeat_count"] = int(last.get("repeat_count", 1)) + 1
        else:
            _config_events.append({"ts": now, "first_ts": now, "repeat_count": 1, "event": "config", **change})
    return {"applied": True, "qos_enabled": _qos_enabled,
            "weights": dict(scheduler.WEIGHTS), "gates": _sched.snapshot()}


@app.get("/control/calls", dependencies=_ADMIN)
async def recent_calls(
    limit: int = 200,
    since: float = 0.0,
    agent: str = "",
    tier: str = "",
    backend: str = "",
    tool: str = "",
    trace_id: str = "",
    ok: str = "",
) -> dict:
    """Most recent tools/call records (newest first) with correlation metadata & optional filters."""
    source = list(_calls)
    if _history.enabled and since > 0 and (not source or since < source[0].get("ts", since)):
        persisted = _history.load_recent(limit=2000, since=since)
        persisted.reverse()
        source = persisted
    rows = [c for c in source if c.get("ts", 0) > since]
    if agent:
        al = agent.lower()
        rows = [c for c in rows if al in str(c.get("agent") or "").lower()]
    if tier:
        rows = [c for c in rows if c.get("tier") == tier]
    if backend:
        bl = backend.lower()
        rows = [c for c in rows if bl in str(c.get("backend") or "").lower()]
    if tool:
        tl = tool.lower()
        rows = [c for c in rows if tl in str(c.get("tool") or "").lower()]
    if trace_id:
        tid = trace_id.lower()
        rows = [c for c in rows if tid in str(c.get("trace_id") or "").lower()]
    if ok in ("true", "false"):
        want_ok = ok == "true"
        rows = [c for c in rows if bool(c.get("ok")) is want_ok]
    rows.reverse()
    return {"n": len(rows), "calls": rows[:max(1, min(limit, 2000))]}


@app.get("/control/policies", dependencies=_ADMIN)
async def get_policies() -> dict:
    """Backend and per-tool QoS classification policies alongside live admission gates."""
    return {
        **_policies.snapshot(),
        "effective_caps": _policies.configured_caps(),
        "gates": _sched.snapshot(),
        "upstreams": _registry.list_public(),
    }


@app.put("/control/policies/upstream/{upstream_name}", dependencies=_ADMIN)
async def set_upstream_policy(upstream_name: str, request: Request) -> JSONResponse:
    body = await request.json()
    try:
        saved = _policies.set_upstream_policy(upstream_name, body if isinstance(body, dict) else {})
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    if saved and saved.get("admission_cap"):
        bid = saved.get("backend_id") or policies.default_backend_for_upstream(upstream_name)
        await _sched.set_capacity(bid, int(saved["admission_cap"]))
    _config_events.append({"ts": time.time(), "event": "policy_upstream",
                           "upstream": upstream_name, "policy": saved})
    return JSONResponse(await get_policies())


@app.delete("/control/policies/upstream/{upstream_name}", dependencies=_ADMIN)
async def delete_upstream_policy(upstream_name: str) -> dict:
    _policies.delete_upstream_policy(upstream_name)
    return await get_policies()


@app.put("/control/policies/tool/{tool_name}", dependencies=_ADMIN)
async def set_tool_policy(tool_name: str, request: Request) -> JSONResponse:
    body = await request.json()
    try:
        saved = _policies.set_tool_policy(tool_name, body if isinstance(body, dict) else {})
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    if saved and saved.get("admission_cap") and saved.get("backend_id"):
        await _sched.set_capacity(saved["backend_id"], int(saved["admission_cap"]))
    _config_events.append({"ts": time.time(), "event": "policy_tool",
                           "tool": tool_name, "policy": saved})
    return JSONResponse(await get_policies())


@app.delete("/control/policies/tool/{tool_name}", dependencies=_ADMIN)
async def delete_tool_policy(tool_name: str) -> dict:
    _policies.delete_tool_policy(tool_name)
    return await get_policies()


@app.get("/control/agents", dependencies=_ADMIN)
async def list_registered_agents() -> dict:
    """Verified agent identities + token metadata (no plaintext secrets), assignments, and sessions."""
    return {
        **_agents.snapshot(),
        "env_auth_enabled": security.agent_auth_enabled(),
        "assignments": _assignments.snapshot(),
        "sessions": sorted(_sessions.values(), key=lambda s: s.get("last_seen", 0), reverse=True)[:100],
    }


@app.post("/control/agents", dependencies=_ADMIN)
async def upsert_registered_agent(request: Request) -> JSONResponse:
    body = await request.json()
    aid = str(body.get("agent_id") or "").strip()
    desc = str(body.get("description") or "")
    dtier = body.get("default_tier")
    try:
        agent_rec = _agents.upsert_agent(aid, description=desc, default_tier=dtier)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    if dtier is not None:
        defaults = dict(_assignments._agent_defaults)
        if dtier in policies.VALID_TIERS:
            defaults[aid] = dtier
        else:
            defaults.pop(aid, None)
        _assignments.set_config(agent_defaults=defaults)
    _trust_log.append({"ts": time.time(), "event": "agent_registered", "agent": aid})
    return JSONResponse({"agent": agent_rec, **(await list_registered_agents())})


@app.delete("/control/agents/{agent_id}", dependencies=_ADMIN)
async def delete_registered_agent(agent_id: str) -> JSONResponse:
    ok = _agents.delete_agent(agent_id)
    if not ok:
        return JSONResponse({"error": "no such agent"}, status_code=404)
    return JSONResponse({"deleted": True, **(await list_registered_agents())})


@app.post("/control/agents/config", dependencies=_ADMIN)
async def set_agent_auth_config(request: Request) -> dict:
    body = await request.json()
    if "require_auth" in body:
        _agents.set_require_auth(bool(body["require_auth"]))
    _trust_log.append({"ts": time.time(), "event": "agent_auth_config",
                       "require_auth": _agents.require_auth})
    return await list_registered_agents()


@app.post("/control/agents/{agent_id}/tokens", dependencies=_ADMIN)
async def mint_registered_agent_token(agent_id: str, request: Request) -> JSONResponse:
    body = await request.json() if (await request.body()) else {}
    label = str(body.get("label") or "default")
    ttl_hours = body.get("ttl_hours")
    try:
        minted = _agents.mint_token(agent_id, label=label, ttl_hours=ttl_hours)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    _trust_log.append({"ts": time.time(), "event": "agent_token_minted",
                       "agent": agent_id, "label": label})
    return JSONResponse(minted)


@app.post("/control/agents/{agent_id}/tokens/{token_id}/revoke", dependencies=_ADMIN)
async def revoke_registered_agent_token(agent_id: str, token_id: str) -> JSONResponse:
    ok = _agents.revoke_token(agent_id, token_id)
    if not ok:
        return JSONResponse({"error": "token not found"}, status_code=404)
    _trust_log.append({"ts": time.time(), "event": "agent_token_revoked",
                       "agent": agent_id, "token_id": token_id})
    return JSONResponse({"revoked": True, **(await list_registered_agents())})


@app.get("/control/clients/onboarding", dependencies=_ADMIN)
async def client_onboarding(request: Request) -> dict:
    """Connection recipe & live verification state for Connect Clients wizard."""
    base = str(request.base_url).rstrip("/")
    rows = sorted(_sessions.values(), key=lambda s: s.get("last_seen", 0), reverse=True)
    return {
        "mcp_url": f"{base}/mcp",
        "mcp_token_required": bool(security.mcp_token()),
        "agent_auth_enabled": security.agent_auth_enabled() or _agents.require_auth,
        "require_agent_auth": _agents.require_auth,
        "registered_agents": [a["agent_id"] for a in _agents.snapshot()["agents"]],
        "sessions": rows[:50],
        "protocol_versions": {"modern": list(mcp_protocol.MODERN_VERSIONS),
                              "legacy": list(mcp_protocol.LEGACY_VERSIONS)},
        "capabilities_matrix": {
            "tools/list": {"supported": True, "multi_upstream": True, "note": "Aggregated & namespaced across ready servers"},
            "tools/call": {"supported": True, "multi_upstream": True, "note": "WFQ-scheduled, admission-gated & trust-inspected"},
            "tasks": {"supported": True, "multi_upstream": False, "note": "Gateway task lifecycle (SEP-2663)"},
            "resources": {"supported": False, "multi_upstream": False, "note": "Planned for P2 multi-upstream expansion"},
            "prompts": {"supported": False, "multi_upstream": False, "note": "Planned for P2 multi-upstream expansion"},
        },
    }


@app.get("/control/tools", dependencies=_ADMIN)
async def tool_catalog() -> dict:
    """Aggregated tool catalog enriched with owning upstream, policy classification, and trust summary."""
    tools: list[dict] = []
    if _registry.has_upstreams():
        raw_tools = _registry.aggregated_catalog()
    elif MCP_SERVER_URL:
        try:
            payload, _ = await _forward(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}).encode())
            raw_tools = ((payload.get("result") or {}).get("tools") or []) if isinstance(payload, dict) else []
        except Exception:
            raw_tools = []
    else:
        raw_tools = []

    ups_by_name = {u["name"]: u for u in _registry.list_public()}
    for t in raw_tools:
        if not isinstance(t, dict):
            continue
        name = str(t.get("name") or "")
        up_name = t.get("_upstream")
        real_name = name
        if _registry.has_upstreams():
            resolved = _registry.resolve(name)
            if resolved is not None:
                up_name = resolved[0].name
                real_name = resolved[1]
        base = classifier.classify({}, {"params": {"name": name, "arguments": {}}})
        eff, src = _policies.resolve(base, upstream_name=up_name, real_tool=real_name, tool_meta=t)
        up_info = ups_by_name.get(up_name or "")
        findings = []
        if up_name:
            up_obj = _registry.get_by_name(up_name)
            if up_obj and up_obj.scorecard:
                findings = [f for f in (up_obj.scorecard.get("findings") or []) if f.get("tool") in (real_name, name)]
        tools.append({
            "name": name,
            "real_name": real_name,
            "upstream": up_name or ("legacy" if MCP_SERVER_URL else None),
            "description": t.get("description") or "",
            "inputSchema": t.get("inputSchema") or t.get("input_schema") or {},
            "annotations": t.get("annotations") or {},
            "classification": {
                "backend_id": eff.backend_id,
                "cost_class": eff.cost_class,
                "effect_class": eff.effect_class,
                "default_tier": eff.tier,
                "policy_source": src,
            },
            "upstream_grade": (up_info or {}).get("grade"),
            "findings": findings,
        })
    return {"n": len(tools), "tools": tools}


@app.post("/control/tools/test", dependencies=_ADMIN)
async def test_tool_execution(request: Request) -> JSONResponse:
    """Execute a tool call through the live gateway QoS pipeline for Tool Explorer."""
    body = await request.json()
    tool_name = str(body.get("tool") or "").strip()
    if not tool_name:
        return JSONResponse({"error": "tool is required"}, status_code=400)
    args = body.get("arguments") or {}
    if not isinstance(args, dict):
        return JSONResponse({"error": "arguments must be a JSON object"}, status_code=400)
    tier = str(body.get("tier") or "interactive").strip().lower()
    agent = str(body.get("agent") or "console-tester").strip() or "console-tester"
    confirm = bool(body.get("confirm", False))

    resolved_meta = _registry.resolve_with_meta(tool_name) if _registry.has_upstreams() else None
    owner_name = resolved_meta[0].name if resolved_meta is not None else None
    real_name = resolved_meta[1] if resolved_meta is not None else tool_name
    tool_meta = resolved_meta[2] if resolved_meta is not None else None
    base = classifier.classify({"x-agent-tier": tier}, {"params": {"name": tool_name, "arguments": args}})
    eff, _ = _policies.resolve(base, explicit_header_tier=tier, upstream_name=owner_name,
                               real_tool=real_name, tool_meta=tool_meta, args=args)
    ann = (tool_meta or {}).get("annotations") if isinstance(tool_meta, dict) else {}
    needs_confirm = eff.effect_class != "READ" or bool(isinstance(ann, dict) and ann.get("destructiveHint"))
    if needs_confirm and not confirm:
        return JSONResponse({
            "error": "confirmation required for write/external/destructive tool test",
            "requires_confirmation": True,
            "effect_class": eff.effect_class,
        }, status_code=409)

    rpc_body = {"jsonrpc": "2.0", "id": f"test-{uuid.uuid4().hex[:8]}",
                "method": "tools/call", "params": {"name": tool_name, "arguments": args}}
    raw = json.dumps(rpc_body).encode("utf-8")
    hdrs = {"x-agent-tier": tier, "x-agent-name": agent}
    t0 = time.perf_counter_ns()
    payload, status = await _tools_call(raw, rpc_body, hdrs, t0, t0, None, auth_agent=None)
    latest_call = _calls[-1] if _calls else None
    return JSONResponse({"response": payload, "trace": latest_call}, status_code=status)


@app.get("/control/alerts", dependencies=_ADMIN)
async def get_alerts() -> dict:
    slo, newly = _alerts.evaluate(
        window_rows=list(_window),
        gates=_sched.snapshot(),
        upstreams=_registry.list_public(),
    )
    if newly:
        asyncio.create_task(_alerts.notify_webhook(newly))
    return _alerts.snapshot(slo=slo)


@app.put("/control/alerts/rules", dependencies=_ADMIN)
async def update_alert_rules(request: Request) -> JSONResponse:
    body = await request.json()
    try:
        rules = _alerts.update_rules(body if isinstance(body, dict) else {})
    except PermissionError as e:
        return JSONResponse({"error": str(e)}, status_code=403)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return JSONResponse({"rules": rules, **(await get_alerts())})


@app.post("/control/alerts/{alert_id}/ack", dependencies=_ADMIN)
async def acknowledge_alert(alert_id: str) -> JSONResponse:
    ack = _alerts.acknowledge(alert_id)
    if ack is None:
        return JSONResponse({"error": "alert not found"}, status_code=404)
    return JSONResponse({"alert": ack, **(await get_alerts())})


@app.get("/control/observability", dependencies=_ADMIN)
async def get_observability() -> dict:
    return {"otel": _otel.status(), "history": _history.status()}


@app.post("/control/observability", dependencies=_ADMIN)
async def update_observability(request: Request) -> JSONResponse:
    body = await request.json()
    try:
        if isinstance(body.get("otel"), dict):
            oc = body["otel"]
            _otel.configure(
                endpoint=oc.get("endpoint"),
                headers=oc.get("headers"),
                service_name=oc.get("service_name"),
            )
        if isinstance(body.get("history"), dict):
            hc = body["history"]
            _history.configure(enabled=hc.get("enabled"), retention_hours=hc.get("retention_hours"))
    except PermissionError as e:
        return JSONResponse({"error": str(e)}, status_code=403)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return JSONResponse(await get_observability())


@app.get("/control/metrics/history", dependencies=_ADMIN)
async def metrics_history(since_hours: float = 24.0, bucket_s: float = 60.0) -> dict:
    since = time.time() - max(0.1, since_hours) * 3600.0
    return {
        "history": _history.status(),
        "buckets": _history.query_buckets(since=since, bucket_s=bucket_s),
    }


@app.get("/control/events", dependencies=_ADMIN)
async def recent_events(limit: int = 100) -> dict:
    """Gateway events, newest first: upstream connects and rescans, assignment changes,
    tools/list scans, configuration changes (caps, weights, QoS on/off). Per-call trust
    decisions are left out (see /trust/state)."""
    trust = [e for e in list(_trust_log) if e.get("event") != "tools_call"]
    rows = sorted(trust + list(_config_events), key=lambda e: e.get("ts", 0), reverse=True)
    return {"events": rows[:max(1, min(limit, 500))]}


@app.get("/control/diagnostics", dependencies=_ADMIN)
async def diagnostics() -> dict:
    """What this gateway is running with. Secrets are reported as set/unset only, and stdio
    programs by name only (no paths)."""
    import platform
    import sys as _sys

    from mcpqos.trust.policy import current_mode
    allow = [os.path.basename(p.strip()) for p in
             os.environ.get("MCPQOS_STDIO_ALLOWLIST", "").split(",") if p.strip()]
    last = _config_events[-1]["ts"] if _config_events else None
    return {
        "version": __version__, "started_ts": _STARTED_TS,
        "uptime_s": round(time.time() - _STARTED_TS, 1),
        "python": platform.python_version(), "platform": f"{platform.system()} {platform.machine()}",
        "executable_is_venv": _sys.prefix != getattr(_sys, "base_prefix", _sys.prefix),
        "qos_enabled": _qos_enabled, "trust_enabled": TRUST_ENABLED, "trust_mode": current_mode(),
        "token_bucket": TOKEN_BUCKET_ENABLED, "tasks_mode": tasks.TASK_MODE,
        "protocol_versions": {"modern": list(mcp_protocol.MODERN_VERSIONS),
                              "legacy": list(mcp_protocol.LEGACY_VERSIONS)},
        "security": {
            "admin_token_set": bool(admin_guard.admin_token()),
            "admin_loopback_allowed": os.environ.get("MCPQOS_ADMIN_LOOPBACK", "1") != "0",
            "admin_port": security.admin_port() or None,
            "mcp_token_set": bool(security.mcp_token()),
            "agent_auth_enabled": security.agent_auth_enabled() or _agents.require_auth,
            "stdio_allowlist": allow,
            "upstream_private_allowed": os.environ.get("MCPQOS_UPSTREAM_ALLOW_PRIVATE") == "1",
            "upstream_dns_recheck": security.dns_recheck_enabled(),
            "max_response_bytes": security.max_response_bytes(),
            "extra_origins": len(_ALLOWED_ORIGINS),
        },
        "counts": {"upstreams": len(_registry.list_public()), "sessions": len(_sessions),
                   "calls_recorded": len(_calls), "window_rows": len(_window),
                   "registered_agents": len(_agents.snapshot()["agents"]),
                   "upstream_policies": len(_policies.snapshot()["upstreams"]),
                   "tool_overrides": len(_policies.snapshot()["tools"])},
        "observability": {"otel": _otel.status(), "history": _history.status()},
        "capabilities_matrix": {
            "tools": {"list": True, "call": True, "multi_upstream": True},
            "tasks": {"supported": True, "multi_upstream": False},
            "resources": {"supported": False, "multi_upstream": False},
            "prompts": {"supported": False, "multi_upstream": False},
        },
        "controller": {"config_updates": len(_config_events), "last_update_ts": last},
        "legacy_target": MCP_SERVER_URL if (MCP_SERVER_URL and not _registry.has_upstreams()) else None,
    }


# ------------------------------------------------------------------------ product console
# The console (mcpqos/ui/static, built from ui/) is static files only; every number it shows
# comes from the guarded /control/* and /trust/state routes above. MCPQOS_UI=0 turns it off.
UI_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ui", "static")
_UI_HEADERS = {"X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff",
               "Referrer-Policy": "no-referrer"}
_INLINE_SCRIPT = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.S | re.I)
_ui_csp_cache: tuple[float, str] | None = None


def _ui_csp() -> str:
    """Content-Security-Policy for the console. Scripts may come only from the gateway itself,
    plus the inline theme script in index.html, allowed by its hash (recomputed when the file
    changes, so a rebuilt console keeps working)."""
    global _ui_csp_cache
    index = os.path.join(UI_DIR, "index.html")
    try:
        mtime = os.path.getmtime(index)
    except OSError:
        mtime = -1.0
    if _ui_csp_cache is None or _ui_csp_cache[0] != mtime:
        hashes = []
        try:
            with open(index, encoding="utf-8") as fh:
                for block in _INLINE_SCRIPT.findall(fh.read()):
                    digest = base64.b64encode(hashlib.sha256(block.encode("utf-8")).digest()).decode()
                    hashes.append(f"'sha256-{digest}'")
        except OSError:
            pass
        csp = ("default-src 'self'; script-src 'self' " + " ".join(hashes) + "; "
               "style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; "
               "connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; "
               "frame-ancestors 'none'")
        _ui_csp_cache = (mtime, csp)
    return _ui_csp_cache[1]


@app.get("/ui", include_in_schema=False)
async def ui_root():
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/ui/")


@app.get("/ui/{path:path}", include_in_schema=False)
async def ui_files(path: str):
    from fastapi.responses import FileResponse, HTMLResponse
    if os.environ.get("MCPQOS_UI", "1") == "0":
        return HTMLResponse("The MCP-QoS console is turned off (MCPQOS_UI=0).", status_code=404)
    index = os.path.join(UI_DIR, "index.html")
    if not os.path.isfile(index):
        return HTMLResponse("The MCP-QoS console is not built. In a source checkout run "
                            "<code>npm --prefix ui ci && npm --prefix ui run build</code>.",
                            status_code=404)
    if path:
        candidate = os.path.normpath(os.path.join(UI_DIR, path))
        if candidate.startswith(UI_DIR + os.sep) and os.path.isfile(candidate):
            return FileResponse(candidate, headers={**_UI_HEADERS, "Cache-Control": "no-cache",
                                                    "Content-Security-Policy": _ui_csp()})
    return FileResponse(index, headers={**_UI_HEADERS, "Cache-Control": "no-cache",
                                        "Content-Security-Policy": _ui_csp()})


def _rpc_ok(req_id, result) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _rpc_err(req_id, code: int, message: str, data=None) -> dict:
    err = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


async def _forward(raw: bytes) -> tuple[dict, int]:
    """Forward a raw JSON-RPC body to the upstream MCP server and return (payload, status)."""
    assert _client is not None
    await security.recheck_upstream_url(MCP_SERVER_URL)
    resp = await _client.post(MCP_SERVER_URL, content=raw,
                              headers={"content-type": "application/json"})
    security.check_http_response_size(resp)
    return resp.json(), resp.status_code


async def _handle_initialize(req_id, body: dict, headers: dict,
                             auth_agent: str | None = None) -> JSONResponse:
    """Answer the MCP handshake as the agent-facing server. Real clients (Claude Code,
    Cursor, Claude Desktop via mcp-remote) send this first; the base research proxy only
    understood tools/call, so agents could not connect. We advertise the tool capability
    and let tools/list + tools/call flow through to the fronted server(s)."""
    info = (body.get("params") or {}).get("clientInfo") or {}
    agent = auth_agent or info.get("name") or "unknown"
    _record_session(
        agent, info.get("version") or "",
        (headers.get("x-agent-tier") or "interactive").lower(),
        verified=bool(auth_agent),
        protocol_version=(body.get("params") or {}).get("protocolVersion"),
    )
    # Mint a Streamable-HTTP session id and remember which agent it belongs to, so a later
    # (stateless) tools/call carrying `mcp-session-id` can be attributed back to this client
    # and matched against the assignment table. Spec-compliant clients echo the header back.
    sid = uuid.uuid4().hex
    _agent_by_session[sid] = agent
    if len(_agent_by_session) > 10_000:  # crude bound; drop an arbitrary old entry
        _agent_by_session.pop(next(iter(_agent_by_session)))
    return JSONResponse(_rpc_ok(req_id, {
        "protocolVersion": PROTOCOL_VERSION,
        "capabilities": {"tools": {"listChanged": False}},
        "serverInfo": {"name": "mcp-qos-proxy", "version": app.version,
                       "trust_enabled": TRUST_ENABLED, "qos_enabled": _qos_enabled},
        "instructions": "Fronted by MCP-QoS: calls are QoS-scheduled and (optionally) "
                        "trust-scored. Set X-Agent-Tier: interactive|batch|background.",
    }), headers={"mcp-session-id": sid})


async def _handle_tools_list(req_id, raw: bytes) -> JSONResponse:
    payload, status = await _tools_list_payload(req_id, raw)
    return JSONResponse(payload, status_code=status)


async def _tools_list_payload(req_id, raw: bytes) -> tuple[dict, int]:
    """Advertise the fronted tools to the agent. With registered upstreams, aggregate their
    tools across all servers; otherwise fall back to the legacy single target. Either way,
    (if trust is on) scan the advertised tools for poisoning + rug-pull drift and withhold
    critical tools under a strict posture."""
    if _registry.has_upstreams():
        payload = _rpc_ok(req_id, {"tools": _registry.aggregated_tools()})
        status = 200
    elif not MCP_SERVER_URL:
        payload = _rpc_ok(req_id, {"tools": []})
        status = 200
    else:
        payload, status = await _forward(raw)
    if not TRUST_ENABLED or not isinstance(payload, dict) or "result" not in payload:
        return payload, status

    from mcpqos.trust.gate import inspect_tools_list
    tools = payload["result"].get("tools", []) or []
    tool_dicts = [t if isinstance(t, dict) else {"name": t} for t in tools]
    findings, exposed = inspect_tools_list(MCP_SERVER_URL, tool_dicts)
    payload["result"]["tools"] = exposed
    withheld = len(tool_dicts) - len(exposed)
    if findings:
        crit = sum(1 for f in findings if f.severity == "critical")
        high = sum(1 for f in findings if f.severity == "high")
        _trust_log.append({"ts": time.time(), "event": "tools_list",
                           "n_tools": len(tool_dicts), "findings": len(findings),
                           "critical": crit, "high": high, "withheld": withheld})
    return payload, status


@app.post("/mcp")
async def proxy(request: Request) -> JSONResponse:
    t_received = time.perf_counter_ns()
    raw = await request.body()
    body = await request.json()
    t_parsed = time.perf_counter_ns()
    hdrs = dict(request.headers)   # Starlette lower-cases header names

    if not mcp_protocol.origin_allowed(hdrs.get("origin"), _ALLOWED_ORIGINS):
        return JSONResponse(_rpc_err(None, mcp_protocol.INVALID_REQUEST, "Origin not allowed"),
                            status_code=403)
    req_id = body.get("id") if isinstance(body, dict) else None
    mcp_refusal = security.check_mcp_auth(hdrs)
    if mcp_refusal is not None:
        return JSONResponse(_rpc_err(req_id, -32001, mcp_refusal[1]),
                            status_code=mcp_refusal[0],
                            headers={"WWW-Authenticate": "Bearer"})
    auth_agent, agent_refusal = security.authenticate_agent(
        hdrs, _claimed_agent_name(hdrs, body), registry=_agents
    )
    if agent_refusal is not None:
        return JSONResponse(_rpc_err(req_id, -32001, agent_refusal[1]),
                            status_code=agent_refusal[0])

    if mcp_protocol.is_modern(hdrs, body):
        return await _proxy_modern(raw, body, hdrs, t_received, t_parsed, auth_agent)

    # --- Legacy era (initialize/session; header-less calls). Unchanged behavior.
    method = body.get("method") if isinstance(body, dict) else None
    if req_id is None and method:            # a notification (no id) — ack and stop.
        return JSONResponse({}, status_code=202)
    if method == "initialize":
        return await _handle_initialize(req_id, body, hdrs, auth_agent=auth_agent)
    if method == "ping":
        return JSONResponse(_rpc_ok(req_id, {}))
    if method == "tools/list":
        return await _handle_tools_list(req_id, raw)
    if method not in (None, "tools/call"):   # unknown method — pass through untouched.
        payload, status = await _forward(raw)
        return JSONResponse(payload, status_code=status)
    payload, status = await _tools_call(raw, body, hdrs, t_received, t_parsed, None,
                                        auth_agent=auth_agent)
    return JSONResponse(payload, status_code=status)


def _server_info() -> dict:
    return {"name": "mcp-qos-proxy", "version": app.version}


def _complete(payload: dict) -> dict:
    """Modern results MUST carry `resultType`; servers SHOULD self-identify in result `_meta`.
    Upstreams (the reference server, legacy MCP servers) omit both, so the gateway adds them."""
    if isinstance(payload, dict) and isinstance(payload.get("result"), dict):
        result = payload["result"]
        result.setdefault("resultType", "complete")
        meta = result.get("_meta")
        if not isinstance(meta, dict):
            meta = result["_meta"] = {}
        meta.setdefault(mcp_protocol.META_SERVER_INFO, _server_info())
    return payload


async def _proxy_modern(raw: bytes, body, hdrs: dict, t_received: int, t_parsed: int,
                        auth_agent: str | None = None) -> JSONResponse:
    """2026-07-28 path: validate, then serve statelessly. No session is read, minted or echoed."""
    req_id = body.get("id") if isinstance(body, dict) else None
    try:
        ctx = mcp_protocol.build_modern_context(hdrs, body)
    except mcp_protocol.ProtocolError as e:
        return JSONResponse(_rpc_err(req_id, e.code, e.message, e.data), status_code=e.http_status)
    if ctx.request_id is None:               # notification: none are defined over HTTP; accept.
        return JSONResponse({}, status_code=202)

    if ctx.method == "server/discover":
        return JSONResponse(_rpc_ok(req_id, {
            "resultType": "complete",
            "supportedVersions": list(mcp_protocol.MODERN_VERSIONS),
            "capabilities": {"tools": {"listChanged": False},
                             "extensions": {tasks.EXTENSION_ID: {}}},
            "_meta": {mcp_protocol.META_SERVER_INFO: _server_info()},
            "instructions": "Fronted by MCP-QoS: calls are QoS-scheduled and (optionally) "
                            "trust-scored. Set X-Agent-Tier: interactive|batch|background.",
            "ttlMs": 60_000, "cacheScope": "public",
        }))
    if ctx.method == "tools/list":
        payload, status = await _tools_list_payload(req_id, raw)
        payload = _complete(payload)
        if isinstance(payload.get("result"), dict):   # CacheableResult: ttlMs + cacheScope required
            payload["result"].setdefault("ttlMs", 30_000)
            payload["result"].setdefault("cacheScope", "public")
        return JSONResponse(payload, status_code=status)
    if ctx.method == "tools/call":
        if _tasks.should_materialize(ctx.client_capabilities):
            # Same hot path, run in the background; only result delivery changes.
            task = _tasks.create(
                owner=_caller_agent(hdrs, ctx, auth_agent=auth_agent),
                runner=lambda: _tools_call(raw, body, hdrs, t_received, t_parsed, ctx,
                                           auth_agent=auth_agent))
            return JSONResponse(_rpc_ok(req_id, task.create_result()))
        payload, status = await _tools_call(raw, body, hdrs, t_received, t_parsed, ctx,
                                            auth_agent=auth_agent)
        return JSONResponse(_complete(payload), status_code=status)
    if ctx.method in ("tasks/get", "tasks/cancel", "tasks/update"):
        return _handle_task_request(ctx, body)
    if ctx.method in ("initialize", "ping", "tasks/result", "tasks/list"):  # not in this revision
        return JSONResponse(_rpc_err(req_id, mcp_protocol.METHOD_NOT_FOUND,
                                     f"Method not found: {ctx.method}"), status_code=404)
    payload, status = await _forward(raw)
    err = payload.get("error") if isinstance(payload, dict) else None
    if isinstance(err, dict) and err.get("code") == mcp_protocol.METHOD_NOT_FOUND:
        status = 404
    return JSONResponse(_complete(payload), status_code=status)


def _handle_task_request(ctx: mcp_protocol.MCPRequestContext, body: dict) -> JSONResponse:
    """tasks/get | tasks/cancel | tasks/update. The task id is the bearer secret (see
    dataplane/tasks.py); an unknown or expired id is indistinguishable from another caller's."""
    req_id = ctx.request_id
    if not tasks.client_opted_in(ctx.client_capabilities):
        return JSONResponse(_rpc_err(
            req_id, mcp_protocol.MISSING_REQUIRED_CLIENT_CAPABILITY, "Missing required client capability",
            data={"requiredCapabilities": {"extensions": {tasks.EXTENSION_ID: {}}}}), status_code=400)
    task_id = ((body.get("params") or {}) if isinstance(body, dict) else {}).get("taskId")
    task = _tasks.get(task_id)
    if task is None:
        return JSONResponse(_rpc_err(req_id, mcp_protocol.INVALID_PARAMS,
                                     "Failed to retrieve task: Task not found"))
    if ctx.method == "tasks/get":
        return JSONResponse(_rpc_ok(req_id, task.get_result()))
    if ctx.method == "tasks/cancel":
        _tasks.cancel(task_id)
        return JSONResponse(_rpc_ok(req_id, {"resultType": "complete"}))
    # tasks/update: this gateway never asks for client input, so no task awaits it.
    return JSONResponse(_rpc_err(req_id, mcp_protocol.INVALID_PARAMS,
                                 "Task is not awaiting input (status: " + task.status + ")"))


async def _tools_call(raw: bytes, body, hdrs: dict, t_received: int, t_parsed: int,
                      ctx: mcp_protocol.MCPRequestContext | None,
                      auth_agent: str | None = None) -> tuple[dict, int]:
    """tools/call for both eras: the QoS algorithm is identical; `ctx` only adds trace fields."""
    req_id = body.get("id") if isinstance(body, dict) else None
    params = (body.get("params") or {}) if isinstance(body, dict) else {}
    params_args = params.get("arguments") or {}
    explicit_hdr_tier = (hdrs.get("x-agent-tier") or hdrs.get("X-Agent-Tier") or "").strip().lower()
    explicit_header_tier = explicit_hdr_tier if explicit_hdr_tier in policies.VALID_TIERS else None

    # --- tools/call: baseline classify + PolicyStore layering for arbitrary/namespaced servers.
    cls = classifier.classify(hdrs, body)
    resolved_meta = _registry.resolve_with_meta(cls.tool) if _registry.has_upstreams() else None
    cls, policy_source = _policies.resolve(
        cls,
        explicit_header_tier=explicit_header_tier,
        upstream_name=resolved_meta[0].name if resolved_meta is not None else None,
        real_tool=resolved_meta[1] if resolved_meta is not None else None,
        tool_meta=resolved_meta[2] if resolved_meta is not None else None,
        args=params_args if isinstance(params_args, dict) else {},
    )

    # Agent → tool assignment layer. Authorization (allowlist, only bites under `enforce`) and
    # tier resolution: an operator-set binding overrides the client-declared header tier, so an
    # tier header is not trusted when a binding exists. With Stage 3 agent tokens enabled,
    # `auth_agent` is authenticated; otherwise the label is self-reported.
    agent = _caller_agent(hdrs, ctx, auth_agent=auth_agent)
    identity_verified = bool(auth_agent)
    if ctx is not None and ctx.modern and (auth_agent or ctx.reported_client_name):
        _record_session(
            agent, ctx.reported_client_version or "", cls.tier,
            verified=identity_verified, protocol_version=ctx.protocol_version,
            force_save=False,
        )
    if not _assignments.is_allowed(agent, cls.tool):
        _trust_log.append({"ts": time.time(), "event": "assignment_block",
                           "agent": agent, "tool": cls.tool, "tier": cls.tier})
        return _rpc_err(
            req_id, -32002, f"agent {agent!r} is not assigned tool {cls.tool!r}",
            data={"agent": agent, "tool": cls.tool}), 200
    eff_tier = _assignments.resolve_tier(agent, cls.tool, cls.tier)
    if eff_tier != cls.tier:
        cls = dataclasses.replace(cls, tier=eff_tier)

    if TRUST_ENABLED:
        from mcpqos.trust.gate import inspect_call
        risk, decision = inspect_call(cls.tool, params_args, effect_class=cls.effect_class)
        _trust_log.append({"ts": time.time(), "event": "tools_call", "tool": cls.tool,
                           "tier": cls.tier, "risk": risk.label, "score": risk.score,
                           "action": decision.action, "signals": risk.signals})
        if decision.blocked:
            return _rpc_err(
                req_id, -32001, f"blocked by MCP-QoS trust policy ({risk.label} risk)",
                data={"risk": risk.as_dict(), "policy": decision.as_dict()}), 200

    out_traceparent, trace_id, span_id = otel.make_traceparent(
        ctx.trace_id if ctx else None,
        ctx.parent_span_id if ctx else None,
    )
    fwd_traceparent = (ctx.traceparent if (ctx and ctx.traceparent) else out_traceparent) if (_otel.enabled or (ctx and ctx.traceparent)) else None

    queue_ms = 0.0
    gate = None
    in_flight: int | None = None
    if _qos_enabled:
        if TOKEN_BUCKET_ENABLED:
            # Policing: if over rate, the WFQ wait below still applies; we just record it.
            await _bucket.allow(cls.tier, cls.tier)
        gate, wait_s = await _sched.acquire(cls.backend_id, cls.tier)
        queue_ms = wait_s * 1000.0
        in_flight = gate.in_flight

    t_dispatched = time.perf_counter_ns()
    resolved = (resolved_meta[0], resolved_meta[1]) if resolved_meta is not None else None
    try:
        if resolved is not None:
            owner, real_name = resolved
            payload, status = await _registry.forward(owner, body, real_name, traceparent=fwd_traceparent)
        elif _registry.has_upstreams():
            payload, status = _rpc_err(req_id, -32601,
                                       f"no fronted server exposes tool {cls.tool!r}"), 200
        elif not MCP_SERVER_URL:
            payload, status = _rpc_err(
                req_id, -32601,
                "no upstream server configured (connect one in /ui/servers, pass --upstream, "
                "or start with --demo)"), 200
        else:
            payload, status = await _forward(raw)
    except Exception as e:  # noqa: BLE001 -- upstream timeout/connect/decode failure
        # Record the failure instead of letting it escape as a bare 500: a call that times
        # out under overload is exactly the outcome the telemetry (ok_frac, p99) and the
        # trace must not silently drop.
        payload = _rpc_err(req_id, -32603, f"upstream error: {type(e).__name__}",
                           data={"detail": str(e)[:200]})
        status = 502
    finally:
        t_forwarded = time.perf_counter_ns()
        t_completed = t_forwarded
        if gate is not None:
            await gate.release()

    server_exec_ms, ok = 0.0, False
    if isinstance(payload, dict):
        result = payload.get("result") or {}
        server_exec_ms = float(result.get("server_exec_ms", 0.0))
        ok = "error" not in payload

    serialize_ms = (t_parsed - t_received) / 1e6
    exec_ms = (t_forwarded - t_dispatched) / 1e6
    parse_ms = (t_completed - t_forwarded) / 1e6
    total_ms = (t_completed - t_received) / 1e6
    # Proxy overhead = everything not the forwarded call and not WFQ queueing.
    proxy_overhead_ms = total_ms - exec_ms - queue_ms

    _window.append((time.time(), cls.tier, cls.backend_id,
                    total_ms, queue_ms, exec_ms, server_exec_ms, ok))
    err = payload.get("error") if isinstance(payload, dict) else None
    session_id = (hdrs.get("mcp-session-id") or hdrs.get("Mcp-Session-Id") or "").strip() or None
    call_rec = {
        "ts": time.time(),
        "agent": agent,
        "identity_verified": identity_verified,
        "tool": cls.tool,
        "tier": cls.tier,
        "backend": cls.backend_id,
        "upstream": resolved[0].name if resolved is not None else None,
        "total_ms": round(total_ms, 3),
        "queue_ms": round(queue_ms, 3),
        "exec_ms": round(exec_ms, 3),
        "server_exec_ms": round(server_exec_ms, 3),
        "ok": ok,
        "status": status,
        "error": (err.get("message") if isinstance(err, dict) else None),
        "trace_id": ctx.trace_id if (ctx and ctx.trace_id) else trace_id,
        "parent_span_id": ctx.parent_span_id if ctx else None,
        "span_id": span_id,
        "session_id": session_id,
        "protocol_era": ctx.era if ctx else "legacy",
        "cost_class": cls.cost_class,
        "effect_class": cls.effect_class,
        "policy_source": policy_source,
    }
    _calls.append(call_rec)
    _history.record_call(call_rec)
    start_wall_ns = int((call_rec["ts"] - total_ms / 1000.0) * 1e9)
    end_wall_ns = int(call_rec["ts"] * 1e9)
    _otel.record_call_span(call_rec, start_ns=start_wall_ns, end_ns=end_wall_ns)

    assert _trace is not None
    _trace.write(Sample(
        ts_ns=t_received, tier=cls.tier, tool=cls.tool, cost_class=cls.cost_class,
        effect_class=cls.effect_class, backend_id=cls.backend_id,
        serialize_ms=round(serialize_ms, 4), queue_ms=round(queue_ms, 4),
        exec_ms=round(exec_ms, 4), server_exec_ms=round(server_exec_ms, 4),
        parse_ms=round(parse_ms, 4), proxy_overhead_ms=round(proxy_overhead_ms, 4),
        total_ms=round(total_ms, 4), ok=ok,
        protocol_era=ctx.era if ctx else "legacy",
        protocol_version=ctx.protocol_version if ctx else None,
        trace_id=ctx.trace_id if ctx else None,
        parent_span_id=ctx.parent_span_id if ctx else None,
        reported_client=ctx.reported_client_name if ctx else None,
        in_flight=in_flight,
    ))
    return payload, status


for _r in app.routes:
    if getattr(_r, "path", None) != "/mcp":
        admin_app.router.routes.append(_r)
