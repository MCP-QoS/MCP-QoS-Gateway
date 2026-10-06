"""MCP 2026-07-28 (modern) protocol support — dual-era proxy, Phase 2A test matrix.

Covers: stateless requests (no initialize / no session), header-body validation, required
`_meta`, version negotiation, server/discover, self-reported clientInfo, W3C trace context,
legacy compatibility, mixed eras, concurrency and restart independence. No lifespan is run,
so nothing is written to disk.
"""
from __future__ import annotations

import asyncio
import base64
import importlib

import httpx
import pytest
from fastapi.testclient import TestClient

from dataplane import mcp_protocol, proxy

V = "2026-07-28"
TP = "00-0af7651916cd43dd8448eb211c80319c-00f067aa0ba902b7-01"


def modern_call(tool="db_query_simple", rid=1, info=None, caps=None, extra_meta=None):
    meta = {mcp_protocol.META_PROTOCOL_VERSION: V,
            mcp_protocol.META_CLIENT_CAPS: {} if caps is None else caps}
    if info is not None:
        meta[mcp_protocol.META_CLIENT_INFO] = info
    meta.update(extra_meta or {})
    return {"jsonrpc": "2.0", "id": rid, "method": "tools/call",
            "params": {"name": tool, "arguments": {}, "_meta": meta}}


def modern_headers(method="tools/call", name="db_query_simple", version=V, **extra):
    h = {"MCP-Protocol-Version": version, "Mcp-Method": method}
    if name is not None:
        h["Mcp-Name"] = name
    h.update(extra)
    return h


class _Upstream:
    """Fake MCP server: records what it was sent, answers like the reference server."""

    def __init__(self, delay=0.0):
        self.sent, self.delay = [], delay

    async def post(self, url, content=None, headers=None):
        import json
        body = json.loads(content)
        self.sent.append(body)
        if self.delay:
            await asyncio.sleep(self.delay)
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body.get("id"),
                                         "result": {"content": [], "server_exec_ms": 1.0}})


class _Trace:
    def __init__(self):
        self.rows = []

    def write(self, sample):
        self.rows.append(sample)


@pytest.fixture
def env(monkeypatch):
    up, trace = _Upstream(), _Trace()
    monkeypatch.setattr(proxy, "_client", up)
    monkeypatch.setattr(proxy, "_trace", trace)
    monkeypatch.setattr(proxy, "_qos_enabled", False)
    monkeypatch.setattr(proxy, "_record_session", lambda *a, **k: None)  # no disk writes
    proxy._window.clear()
    proxy._agent_by_session.clear()
    return TestClient(proxy.app), up, trace


# ── stateless modern requests ────────────────────────────────────────────────

def test_modern_call_without_initialize(env):
    tc, up, _ = env
    r = tc.post("/mcp", json=modern_call(), headers=modern_headers())
    assert r.status_code == 200
    res = r.json()["result"]
    assert res["resultType"] == "complete"
    assert res["_meta"][mcp_protocol.META_SERVER_INFO]["name"] == "mcp-qos-proxy"
    assert "mcp-session-id" not in r.headers
    assert len(up.sent) == 1


def test_spurious_session_id_is_ignored_not_echoed(env):
    tc, _, _ = env
    proxy._agent_by_session["abc"] = "someone-else"
    r = tc.post("/mcp", json=modern_call(), headers=modern_headers(**{"Mcp-Session-Id": "abc"}))
    assert r.status_code == 200
    assert "mcp-session-id" not in r.headers
    assert proxy._caller_agent({"mcp-session-id": "abc"},
                               mcp_protocol.build_modern_context(
                                   {k.lower(): v for k, v in modern_headers().items()},
                                   modern_call())) == "unknown"


def test_two_sequential_modern_requests_share_no_state(env):
    tc, _, _ = env
    for rid in (1, 2):
        r = tc.post("/mcp", json=modern_call(rid=rid), headers=modern_headers())
        assert r.status_code == 200 and r.json()["id"] == rid
    assert proxy._agent_by_session == {}


@pytest.mark.asyncio
async def test_two_concurrent_modern_requests_are_independent(monkeypatch):
    up = _Upstream(delay=0.2)
    monkeypatch.setattr(proxy, "_client", up)
    monkeypatch.setattr(proxy, "_trace", _Trace())
    monkeypatch.setattr(proxy, "_qos_enabled", False)
    transport = httpx.ASGITransport(app=proxy.app)
    loop = asyncio.get_running_loop()
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        t0 = loop.time()
        r1, r2 = await asyncio.gather(
            c.post("/mcp", json=modern_call(rid="a", info={"name": "A", "version": "1"}),
                   headers=modern_headers()),
            c.post("/mcp", json=modern_call(rid="b", info={"name": "B", "version": "1"}),
                   headers=modern_headers()))
        elapsed = loop.time() - t0
    assert elapsed < 0.35   # served in parallel (2 x 0.2 s upstream), not serialized
    assert (r1.json()["id"], r2.json()["id"]) == ("a", "b")
    assert all("mcp-session-id" not in r.headers for r in (r1, r2))


def test_modern_request_after_restart(monkeypatch):
    """A fresh process (module reloaded: empty session tables) serves a modern request."""
    fresh = importlib.reload(proxy)
    try:
        monkeypatch.setattr(fresh, "_client", _Upstream())
        monkeypatch.setattr(fresh, "_trace", _Trace())
        assert fresh._agent_by_session == {} and fresh._sessions == {}
        r = TestClient(fresh.app).post("/mcp", json=modern_call(), headers=modern_headers())
        assert r.status_code == 200 and r.json()["result"]["resultType"] == "complete"
    finally:
        importlib.reload(proxy)


# ── header / body validation ─────────────────────────────────────────────────

def _err(r, status, code):
    assert r.status_code == status, r.text
    assert r.json()["error"]["code"] == code


def test_mismatched_method_header_rejected(env):
    tc, up, _ = env
    _err(tc.post("/mcp", json=modern_call(), headers=modern_headers(method="resources/read")),
         400, mcp_protocol.HEADER_MISMATCH)
    assert up.sent == []


def test_missing_method_header_rejected(env):
    tc, _, _ = env
    h = modern_headers(); del h["Mcp-Method"]
    _err(tc.post("/mcp", json=modern_call(), headers=h), 400, mcp_protocol.HEADER_MISMATCH)


def test_mismatched_name_header_rejected(env):
    tc, up, _ = env
    _err(tc.post("/mcp", json=modern_call(), headers=modern_headers(name="file_read")),
         400, mcp_protocol.HEADER_MISMATCH)
    assert up.sent == []


def test_missing_name_header_rejected(env):
    tc, _, _ = env
    _err(tc.post("/mcp", json=modern_call(), headers=modern_headers(name=None)),
         400, mcp_protocol.HEADER_MISMATCH)


def test_base64_name_header_accepted(env):
    tc, _, _ = env
    tool = "wéather tool"
    enc = "=?base64?" + base64.b64encode(tool.encode()).decode() + "?="
    r = tc.post("/mcp", json=modern_call(tool=tool), headers=modern_headers(name=enc))
    assert r.status_code == 200


def test_malformed_base64_name_rejected(env):
    tc, _, _ = env
    _err(tc.post("/mcp", json=modern_call(), headers=modern_headers(name="=?base64?!!!?=")),
         400, mcp_protocol.HEADER_MISMATCH)


def test_version_header_body_mismatch_rejected(env):
    tc, _, _ = env
    _err(tc.post("/mcp", json=modern_call(), headers=modern_headers(version="2026-08-01")),
         400, mcp_protocol.HEADER_MISMATCH)


def test_missing_version_header_with_modern_meta_rejected(env):
    tc, _, _ = env
    h = modern_headers(); del h["MCP-Protocol-Version"]
    _err(tc.post("/mcp", json=modern_call(), headers=h), 400, mcp_protocol.HEADER_MISMATCH)


def test_unsupported_version_lists_supported(env):
    tc, _, _ = env
    body = modern_call()
    body["params"]["_meta"][mcp_protocol.META_PROTOCOL_VERSION] = "2099-01-01"
    r = tc.post("/mcp", json=body, headers=modern_headers(version="2099-01-01"))
    _err(r, 400, mcp_protocol.UNSUPPORTED_PROTOCOL_VERSION)
    data = r.json()["error"]["data"]
    assert V in data["supported"] and data["requested"] == "2099-01-01"


def test_missing_client_capabilities_rejected(env):
    tc, _, _ = env
    body = modern_call()
    del body["params"]["_meta"][mcp_protocol.META_CLIENT_CAPS]
    _err(tc.post("/mcp", json=body, headers=modern_headers()), 400, mcp_protocol.INVALID_PARAMS)


def test_modern_header_without_meta_version_rejected(env):
    tc, _, _ = env
    body = modern_call()
    del body["params"]["_meta"][mcp_protocol.META_PROTOCOL_VERSION]
    _err(tc.post("/mcp", json=body, headers=modern_headers()), 400, mcp_protocol.INVALID_PARAMS)


# ── self-reported client info ────────────────────────────────────────────────

def test_client_info_logged_as_reported_not_authenticated(env):
    tc, _, trace = env
    r = tc.post("/mcp", json=modern_call(info={"name": "cursor", "version": "3.1"}),
                headers=modern_headers())
    assert r.status_code == 200
    assert trace.rows[-1].reported_client == "cursor"
    assert trace.rows[-1].protocol_era == "modern"


def test_client_info_absent_still_accepted(env):
    tc, _, trace = env
    assert tc.post("/mcp", json=modern_call(), headers=modern_headers()).status_code == 200
    assert trace.rows[-1].reported_client is None


@pytest.mark.parametrize("info", ["cursor", {"version": "1"}, {"name": 7}, {"name": "x", "version": 2}])
def test_malformed_client_info_rejected(env, info):
    tc, _, _ = env
    _err(tc.post("/mcp", json=modern_call(info=info), headers=modern_headers()),
         400, mcp_protocol.INVALID_PARAMS)


# ── W3C trace context ────────────────────────────────────────────────────────

def test_traceparent_recorded_and_propagated(env):
    tc, up, trace = env
    r = tc.post("/mcp", json=modern_call(extra_meta={"traceparent": TP}), headers=modern_headers())
    assert r.status_code == 200
    assert trace.rows[-1].trace_id == "0af7651916cd43dd8448eb211c80319c"
    assert trace.rows[-1].parent_span_id == "00f067aa0ba902b7"
    assert up.sent[-1]["params"]["_meta"]["traceparent"] == TP   # forwarded unchanged


def test_no_traceparent_still_works(env):
    tc, _, trace = env
    assert tc.post("/mcp", json=modern_call(), headers=modern_headers()).status_code == 200
    assert trace.rows[-1].trace_id is None


@pytest.mark.parametrize("bad", ["garbage", "00-" + "0" * 32 + "-00f067aa0ba902b7-01",
                                 "ff-0af7651916cd43dd8448eb211c80319c-00f067aa0ba902b7-01"])
def test_invalid_traceparent_ignored_not_rejected(env, bad):
    tc, _, trace = env
    r = tc.post("/mcp", json=modern_call(extra_meta={"traceparent": bad}), headers=modern_headers())
    assert r.status_code == 200 and trace.rows[-1].trace_id is None


# ── discover / list / removed methods ────────────────────────────────────────

def test_server_discover(env):
    tc, up, _ = env
    body = {"jsonrpc": "2.0", "id": "d1", "method": "server/discover",
            "params": {"_meta": {mcp_protocol.META_PROTOCOL_VERSION: V,
                                 mcp_protocol.META_CLIENT_CAPS: {}}}}
    r = tc.post("/mcp", json=body, headers=modern_headers(method="server/discover", name=None))
    assert r.status_code == 200
    res = r.json()["result"]
    assert res["resultType"] == "complete" and res["supportedVersions"] == [V]
    assert "tools" in res["capabilities"]
    assert res["_meta"][mcp_protocol.META_SERVER_INFO]["name"] == "mcp-qos-proxy"
    assert up.sent == []   # answered by the gateway itself


def test_modern_tools_list_is_cacheable(env):
    tc, up, _ = env
    up.post = _list_answer
    body = {"jsonrpc": "2.0", "id": 3, "method": "tools/list",
            "params": {"_meta": {mcp_protocol.META_PROTOCOL_VERSION: V,
                                 mcp_protocol.META_CLIENT_CAPS: {}}}}
    r = tc.post("/mcp", json=body, headers=modern_headers(method="tools/list", name=None))
    res = r.json()["result"]
    assert res["resultType"] == "complete" and res["cacheScope"] in ("public", "private")
    assert isinstance(res["ttlMs"], int)


async def _list_answer(url, content=None, headers=None):
    return httpx.Response(200, json={"jsonrpc": "2.0", "id": 3,
                                     "result": {"tools": [{"name": "db_query_simple"}]}})


def test_modern_ping_is_method_not_found(env):
    tc, _, _ = env
    body = {"jsonrpc": "2.0", "id": 9, "method": "ping",
            "params": {"_meta": {mcp_protocol.META_PROTOCOL_VERSION: V,
                                 mcp_protocol.META_CLIENT_CAPS: {}}}}
    _err(tc.post("/mcp", json=body, headers=modern_headers(method="ping", name=None)),
         404, mcp_protocol.METHOD_NOT_FOUND)


def test_get_on_mcp_endpoint_is_405(env):
    tc, _, _ = env
    assert tc.get("/mcp").status_code == 405


def test_foreign_origin_rejected(env):
    tc, up, _ = env
    r = tc.post("/mcp", json=modern_call(), headers=modern_headers(Origin="https://evil.example"))
    assert r.status_code == 403 and up.sent == []
    ok = tc.post("/mcp", json=modern_call(), headers=modern_headers(Origin="http://localhost:5175"))
    assert ok.status_code == 200


# ── legacy compatibility ─────────────────────────────────────────────────────

def test_legacy_initialize_still_works(env):
    tc, _, _ = env
    r = tc.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize",
                              "params": {"clientInfo": {"name": "old-client", "version": "1"}}})
    assert r.status_code == 200
    assert "mcp-session-id" in r.headers
    assert "resultType" not in r.json()["result"]          # legacy reply unchanged


def test_legacy_headerless_call_unchanged(env):
    """The shape every experiment's load generator sends: no protocol headers, no _meta."""
    tc, _, trace = env
    r = tc.post("/mcp", json={"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                              "params": {"name": "db_query_simple", "arguments": {}}},
                headers={"X-Agent-Tier": "batch"})
    assert r.status_code == 200
    assert "resultType" not in r.json()["result"]
    assert trace.rows[-1].protocol_era == "legacy" and trace.rows[-1].tier == "batch"


def test_mixed_legacy_and_modern_clients(env):
    tc, _, trace = env
    init = tc.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                 "params": {"clientInfo": {"name": "legacy-agent", "version": "1"}}})
    sid = init.headers["mcp-session-id"]
    legacy = tc.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                   "params": {"name": "db_query_simple", "arguments": {}}},
                     headers={"Mcp-Session-Id": sid})
    modern = tc.post("/mcp", json=modern_call(rid=3, info={"name": "modern-agent", "version": "2"}),
                     headers=modern_headers())
    assert legacy.status_code == modern.status_code == 200
    assert proxy._caller_agent({"mcp-session-id": sid}) == "legacy-agent"
    assert [r.protocol_era for r in trace.rows[-2:]] == ["legacy", "modern"]


def test_legacy_version_header_stays_legacy():
    assert not mcp_protocol.is_modern({"mcp-protocol-version": "2025-11-25"},
                                      {"method": "tools/call", "params": {}})
    assert not mcp_protocol.is_modern({}, {"method": "initialize"})
    assert mcp_protocol.is_modern({"mcp-protocol-version": V}, {"method": "tools/call"})


# ── QoS path is the same for both eras ───────────────────────────────────────

def test_modern_call_goes_through_admission(env, monkeypatch):
    tc, _, _ = env
    monkeypatch.setattr(proxy, "_qos_enabled", True)
    r = tc.post("/mcp", json=modern_call(), headers=modern_headers(**{"X-Agent-Tier": "interactive"}))
    assert r.status_code == 200
    assert proxy._window[-1][1:3] == ("interactive", "postgres")
    assert proxy._sched.snapshot()["postgres"]["in_flight"] == 0
