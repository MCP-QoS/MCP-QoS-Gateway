"""Tests for the product console API routes and static UI serving in mcpqos.dataplane.proxy."""
from __future__ import annotations

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from dataplane import proxy

LOCAL = ("127.0.0.1", 50000)
REMOTE = ("203.0.113.9", 50000)


class _FakeResponse:
    def __init__(self, payload: dict, status_code: int = 200):
        self._payload = payload
        self.status_code = status_code

    def json(self) -> dict:
        return self._payload


class _FakeUpstreamClient:
    async def post(self, url: str, content: bytes = b"", headers: dict | None = None):
        req = json.loads(content)
        return _FakeResponse({
            "jsonrpc": "2.0",
            "id": req.get("id"),
            "result": {"content": [{"type": "text", "text": "ok"}], "server_exec_ms": 1.2},
        })


class _Trace:
    def __init__(self):
        self.rows = []

    def write(self, sample):
        self.rows.append(sample)


@pytest.fixture(autouse=True)
def _clean_state(monkeypatch):
    for k in ("MCPQOS_ADMIN_TOKEN", "MCPQOS_ADMIN_LOOPBACK", "MCPQOS_ALLOWED_ORIGINS",
              "MCPQOS_STDIO_ALLOWLIST", "MCPQOS_UPSTREAM_ALLOW_PRIVATE", "MCPQOS_UI"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(proxy, "_client", _FakeUpstreamClient())
    monkeypatch.setattr(proxy, "_trace", _Trace())
    monkeypatch.setattr(proxy, "_qos_enabled", False)
    proxy._window.clear()
    proxy._calls.clear()
    proxy._config_events.clear()
    proxy._trust_log.clear()


def _client(addr=LOCAL, base="http://127.0.0.1:8010") -> TestClient:
    return TestClient(proxy.app, base_url=base, client=addr)


def _call(tc: TestClient, tool: str = "file_read", tier: str = "interactive", agent: str = "claude-code", req_id: int = 1):
    return tc.post(
        "/mcp",
        headers={"X-Agent-Tier": tier, "X-Agent-Name": agent},
        json={"jsonrpc": "2.0", "id": req_id, "method": "tools/call",
              "params": {"name": tool, "arguments": {"path": "README.md"}}},
    )


def test_control_calls_records_and_honours_since_and_limit():
    tc = _client()
    assert _call(tc, tool="file_read", tier="interactive", agent="agent-a", req_id=1).status_code == 200
    t_mid = tc.get("/control/calls").json()["calls"][0]["ts"]
    assert _call(tc, tool="db_query_simple", tier="batch", agent="agent-b", req_id=2).status_code == 200
    assert _call(tc, tool="slow_api", tier="background", agent="agent-c", req_id=3).status_code == 200

    all_calls = tc.get("/control/calls").json()
    assert all_calls["n"] == 3
    # Newest first
    assert [c["agent"] for c in all_calls["calls"]] == ["agent-c", "agent-b", "agent-a"]
    first = all_calls["calls"][-1]
    assert first["tool"] == "file_read"
    assert first["tier"] == "interactive"
    assert first["ok"] is True

    limited = tc.get("/control/calls", params={"limit": 2}).json()
    assert limited["n"] == 3
    assert [c["agent"] for c in limited["calls"]] == ["agent-c", "agent-b"]

    since = tc.get("/control/calls", params={"since": t_mid}).json()
    assert [c["agent"] for c in since["calls"]] == ["agent-c", "agent-b"]


def test_control_events_merges_config_and_omits_tools_call():
    tc = _client()
    proxy._trust_log.append({"ts": 100.0, "event": "tools_call", "tool": "file_read", "action": "allow"})
    proxy._trust_log.append({"ts": 101.0, "event": "upstream_connect", "server": "demo", "status": "ready"})

    r = tc.post("/control/config", json={"caps": {"fs": 12}})
    assert r.status_code == 200

    events = tc.get("/control/events").json()["events"]
    kinds = [e["event"] for e in events]
    assert "tools_call" not in kinds
    assert "config" in kinds
    assert "upstream_connect" in kinds
    assert events[0]["event"] == "config"
    assert events[0]["caps"] == {"fs": 12}


def test_control_diagnostics_omits_secrets_and_full_paths(monkeypatch):
    secret = "super-secret-admin-token-xyz"
    monkeypatch.setenv("MCPQOS_ADMIN_TOKEN", secret)
    monkeypatch.setenv("MCPQOS_STDIO_ALLOWLIST", "/usr/local/bin/npx,/opt/homebrew/bin/uvx")
    tc = _client()

    r = tc.get("/control/diagnostics", headers={"Authorization": f"Bearer {secret}"})
    assert r.status_code == 200
    body = r.json()
    raw = r.text
    assert secret not in raw
    assert body["security"]["admin_token_set"] is True
    assert body["security"]["stdio_allowlist"] == ["npx", "uvx"]
    assert "/usr/local/bin" not in raw and "/opt/homebrew/bin" not in raw


def test_control_upstream_detail_returns_404_for_unknown_id():
    tc = _client()
    r = tc.get("/control/upstreams/does-not-exist")
    assert r.status_code == 404
    assert r.json()["error"] == "no such upstream"


def test_ui_serves_spa_and_blocks_traversal_and_disable_flag(monkeypatch):
    tc = _client()

    r_root = tc.get("/ui/", follow_redirects=False)
    assert r_root.status_code == 200
    assert "text/html" in r_root.headers["content-type"]
    assert "<div id=\"root\"></div>" in r_root.text
    assert r_root.headers.get("x-frame-options") == "DENY"

    r_redir = tc.get("/ui", follow_redirects=False)
    assert r_redir.status_code == 307
    assert r_redir.headers["location"] == "/ui/"

    r_spa = tc.get("/ui/servers")
    assert r_spa.status_code == 200
    assert "<div id=\"root\"></div>" in r_spa.text

    r_trav = tc.get("/ui/../pyproject.toml")
    assert "mcp-qos" not in r_trav.text or "<div id=\"root\"></div>" in r_trav.text
    # Direct route-handler check against path traversal bypassing URL normalization
    resp = asyncio.run(proxy.ui_files("../../../pyproject.toml"))
    assert "pyproject.toml" not in getattr(resp, "path", "")

    monkeypatch.setenv("MCPQOS_UI", "0")
    r_off = tc.get("/ui/")
    assert r_off.status_code == 404
    assert "MCPQOS_UI=0" in r_off.text


@pytest.mark.parametrize("path", [
    "/control/calls",
    "/control/events",
    "/control/diagnostics",
    "/control/upstreams/unknown-id",
])
def test_new_console_routes_refuse_cross_site_origin_and_remote(path):
    r_origin = _client(LOCAL).get(path, headers={"Origin": "https://evil.example"})
    assert r_origin.status_code == 403
    r_remote = _client(REMOTE).get(path)
    assert r_remote.status_code == 403
