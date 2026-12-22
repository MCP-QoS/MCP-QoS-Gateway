"""Stage 3 security tests: S1 agent identity, S2 /mcp auth, S5 DNS re-check & response cap,
and separate loopback management listener."""
from __future__ import annotations

import asyncio
import json
import socket

import pytest
from fastapi.testclient import TestClient

from mcpqos.cli.main import config_items, main as cli_main
from mcpqos.dataplane import proxy, security
from mcpqos.dataplane.upstreams import Upstream, UpstreamRegistry

LOCAL = ("127.0.0.1", 50000)
REMOTE = ("203.0.113.9", 50000)


class _FakeResp:
    def __init__(self, payload: dict, status_code: int = 200, headers: dict | None = None,
                 content: bytes | None = None):
        self._payload = payload
        self.status_code = status_code
        self.headers = headers or {"content-type": "application/json"}
        raw = json.dumps(payload).encode("utf-8") if content is None else content
        self.content = raw
        self.text = raw.decode("utf-8", errors="ignore")

    def json(self) -> dict:
        return self._payload


class _FakeClient:
    def __init__(self, resp: _FakeResp | None = None):
        self.resp = resp

    async def post(self, url: str, content: bytes = b"", json: dict | None = None,
                   headers: dict | None = None):
        if self.resp is not None:
            return self.resp
        req = json if json is not None else __import__("json").loads(content)
        return _FakeResp({
            "jsonrpc": "2.0",
            "id": req.get("id"),
            "result": {"content": [{"type": "text", "text": "ok"}], "server_exec_ms": 1.0},
        })


class _Trace:
    def __init__(self):
        self.rows = []

    def write(self, sample):
        self.rows.append(sample)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for k in (
        "MCPQOS_ADMIN_TOKEN", "MCPQOS_ADMIN_LOOPBACK", "MCPQOS_ALLOWED_ORIGINS",
        "MCPQOS_ADMIN_PORT", "MCPQOS_MCP_TOKEN", "MCPQOS_AGENT_TOKENS",
        "MCPQOS_AGENT_SIGNING_KEY", "MCPQOS_UPSTREAM_ALLOW_PRIVATE",
        "MCPQOS_UPSTREAM_ALLOW_HOSTS", "MCPQOS_UPSTREAM_DNS_RECHECK",
        "MCPQOS_MAX_RESPONSE_BYTES", "MCPQOS_UI",
    ):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(proxy, "_client", _FakeClient())
    monkeypatch.setattr(proxy, "_trace", _Trace())
    monkeypatch.setattr(proxy, "_qos_enabled", False)
    proxy._window.clear()
    proxy._calls.clear()
    proxy._config_events.clear()
    proxy._trust_log.clear()
    proxy._assignments.set_config(enforce=False, agent_defaults={})
    proxy._assignments._bindings.clear()


def _call_body(tool: str = "file_read", req_id: int = 1) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, "method": "tools/call",
            "params": {"name": tool, "arguments": {"path": "README.md"}}}


# ------------------------------------------------------------------ S2: /mcp auth
def test_s2_mcp_bearer_token_when_configured(monkeypatch):
    tc = TestClient(proxy.app, base_url="http://127.0.0.1:8010", client=LOCAL)
    assert tc.post("/mcp", json=_call_body()).status_code == 200

    monkeypatch.setenv("MCPQOS_MCP_TOKEN", "mcp-secret-123")
    r_missing = tc.post("/mcp", json=_call_body())
    assert r_missing.status_code == 401
    assert r_missing.headers.get("www-authenticate") == "Bearer"

    r_bad = tc.post("/mcp", json=_call_body(), headers={"Authorization": "Bearer wrong"})
    assert r_bad.status_code == 401

    r_ok = tc.post("/mcp", json=_call_body(), headers={"Authorization": "Bearer mcp-secret-123"})
    assert r_ok.status_code == 200

    r_hdr = tc.post("/mcp", json=_call_body(), headers={"X-MCPQoS-Token": "mcp-secret-123"})
    assert r_hdr.status_code == 200


# ------------------------------------------------------------------ S1: agent identity
def test_s1_static_agent_tokens_and_impersonation_guard(monkeypatch):
    monkeypatch.setenv("MCPQOS_AGENT_TOKENS", "claude-code=tok-a,indexer=tok-b")
    proxy._assignments.set_binding("claude-code", "file_read", "interactive")
    proxy._assignments.set_config(enforce=True)

    tc = TestClient(proxy.app, base_url="http://127.0.0.1:8010", client=LOCAL)

    # Missing or wrong token -> 401
    assert tc.post("/mcp", json=_call_body(), headers={"X-Agent-Name": "claude-code"}).status_code == 401
    assert tc.post("/mcp", json=_call_body(), headers={"X-Agent-Token": "bad"}).status_code == 401

    # Impersonation attempt: indexer token claiming X-Agent-Name: claude-code -> 403
    r_spoof = tc.post("/mcp", json=_call_body(),
                      headers={"X-Agent-Token": "tok-b", "X-Agent-Name": "claude-code"})
    assert r_spoof.status_code == 403

    # Valid claude-code token without X-Agent-Name succeeds and attributes to claude-code
    r_ok = tc.post("/mcp", json=_call_body(), headers={"X-Agent-Token": "tok-a"})
    assert r_ok.status_code == 200
    assert proxy._calls[-1]["agent"] == "claude-code"

    # Valid indexer token is blocked by assignment enforcement (indexer is not bound to file_read)
    r_blk = tc.post("/mcp", json=_call_body(), headers={"X-Agent-Token": "tok-b"})
    assert r_blk.status_code == 200
    assert "not assigned tool" in r_blk.json()["error"]["message"]


def test_s1_signed_agent_tokens_with_s2_mcp_token(monkeypatch, capsys):
    monkeypatch.setenv("MCPQOS_AGENT_SIGNING_KEY", "hmac-signing-key-xyz")
    monkeypatch.setenv("MCPQOS_MCP_TOKEN", "gateway-bearer-xyz")

    assert cli_main(["token", "report-bot"]) == 0
    tok = capsys.readouterr().out.strip()
    assert tok.startswith("v1.")

    tc = TestClient(proxy.app, base_url="http://127.0.0.1:8010", client=LOCAL)
    # Needs both /mcp bearer token and X-Agent-Token
    assert tc.post("/mcp", json=_call_body(),
                   headers={"Authorization": "Bearer gateway-bearer-xyz"}).status_code == 401

    r = tc.post("/mcp", json=_call_body(), headers={
        "Authorization": "Bearer gateway-bearer-xyz",
        "X-Agent-Token": tok,
    })
    assert r.status_code == 200
    assert proxy._calls[-1]["agent"] == "report-bot"


# ------------------------------------------------------------------ S5: DNS recheck & size cap
def test_s5_dns_recheck_blocks_rebinding_on_forward(monkeypatch):
    reg = UpstreamRegistry()
    up = Upstream(id="up_1", name="rebind", transport="http", target="http://rebind.example/mcp",
                  status="ready")
    reg._http = _FakeClient()

    # Simulate DNS rebinding to cloud metadata address between connect and forward
    def fake_getaddrinfo(host, port, proto=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, proto, "", ("169.254.169.254", port))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(PermissionError, match="link-local"):
        asyncio.run(reg.forward(up, _call_body(), "file_read"))


def test_s5_response_size_cap_rejects_oversized_replies(monkeypatch):
    monkeypatch.setenv("MCPQOS_MAX_RESPONSE_BYTES", "64")

    # 1. Oversized Content-Length header on legacy _forward
    big_hdr_resp = _FakeResp(
        {"jsonrpc": "2.0", "id": 1, "result": {}},
        headers={"content-type": "application/json", "content-length": "9999"},
    )
    monkeypatch.setattr(proxy, "_client", _FakeClient(big_hdr_resp))
    tc = TestClient(proxy.app, base_url="http://127.0.0.1:8010", client=LOCAL)
    r = tc.post("/mcp", json=_call_body())
    assert r.status_code == 502
    assert "ResponseTooLargeError" in r.json()["error"]["message"]
    assert proxy._calls[-1]["ok"] is False

    # 2. Oversized body on UpstreamRegistry._http_rpc
    big_body = _FakeResp({"jsonrpc": "2.0", "id": 1, "result": {"data": "x" * 200}})
    reg = UpstreamRegistry()
    reg._http = _FakeClient(big_body)
    up = Upstream(id="up_1", name="local", transport="http", target="http://127.0.0.1:8001/mcp",
                  status="ready")
    with pytest.raises(security.ResponseTooLargeError):
        asyncio.run(reg.forward(up, _call_body(), "file_read"))


# ------------------------------------------------------------------ split management listener
def test_split_management_listener_hides_admin_on_public_port(monkeypatch):
    monkeypatch.setenv("MCPQOS_ADMIN_PORT", "8011")
    monkeypatch.setenv("MCPQOS_MCP_TOKEN", "secret-mcp")
    monkeypatch.setenv("MCPQOS_AGENT_TOKENS", "a=secret-agent")
    monkeypatch.setenv("MCPQOS_AGENT_SIGNING_KEY", "secret-hmac")

    pub = TestClient(proxy.app, base_url="http://127.0.0.1:8010", client=LOCAL)
    adm = TestClient(proxy.admin_app, base_url="http://127.0.0.1:8011", client=LOCAL)
    adm_remote = TestClient(proxy.admin_app, base_url="http://127.0.0.1:8011", client=REMOTE)

    # Public port keeps /healthz and /mcp, refuses /control, /trust/state, /ui
    assert pub.get("/healthz").status_code == 200
    assert pub.get("/control/diagnostics").status_code == 404
    assert pub.get("/trust/state").status_code == 404
    assert pub.get("/ui/").status_code == 404

    # Admin port serves /control/*, /trust/state, /ui/ locally, refuses remote, and has no /mcp
    assert adm.get("/ui/").status_code == 200
    assert adm.post("/mcp", json=_call_body()).status_code == 404
    assert adm_remote.get("/control/diagnostics").status_code == 403

    diag = adm.get("/control/diagnostics")
    assert diag.status_code == 200
    sec = diag.json()["security"]
    assert sec["admin_port"] == 8011
    assert sec["mcp_token_set"] is True
    assert sec["agent_auth_enabled"] is True
    assert sec["upstream_dns_recheck"] is True
    for secret in ("secret-mcp", "secret-agent", "secret-hmac"):
        assert secret not in diag.text

    # CLI config masks secrets
    items = dict((k, v) for k, v, _ in config_items())
    assert items["MCPQOS_MCP_TOKEN"] == "set"
    assert items["MCPQOS_AGENT_TOKENS"] == "set"
    assert items["MCPQOS_AGENT_SIGNING_KEY"] == "set"
    assert items["MCPQOS_ADMIN_PORT"] == "8011"


def test_cli_rejects_same_admin_port_as_gateway(capsys):
    assert cli_main(["serve", "--port", "8010", "--admin-port", "8010"]) == 2
    assert "must differ" in capsys.readouterr().out
