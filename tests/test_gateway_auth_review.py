"""Regression tests for the gateway security review: OAuth callback escaping and console CSP,
protected-agent impersonation through the modern clientInfo field, and stray bearer headers on
an open gateway."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re

import pytest
from fastapi.testclient import TestClient

from mcpqos.dataplane import mcp_protocol, proxy
from mcpqos.dataplane.agent_registry import AgentRegistry

LOCAL = ("127.0.0.1", 50000)


class _FakeHttpClient:
    async def post(self, url: str, content: bytes = b"", headers: dict | None = None):
        req = json.loads(content)

        class _R:
            status_code = 200
            headers = {"content-type": "application/json"}

            def json(self):
                return {"jsonrpc": "2.0", "id": req.get("id"), "result": {"server_exec_ms": 1.0}}

        return _R()


class _Trace:
    def write(self, sample):
        pass


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    for k in ("MCPQOS_AGENT_TOKENS", "MCPQOS_AGENT_SIGNING_KEY", "MCPQOS_ADMIN_TOKEN", "MCPQOS_MCP_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(proxy, "_agents", AgentRegistry(str(tmp_path / "agents.json")))
    monkeypatch.setattr(proxy, "_client", _FakeHttpClient())
    monkeypatch.setattr(proxy, "_trace", _Trace())
    proxy._calls.clear()


def _client() -> TestClient:
    return TestClient(proxy.app, base_url="http://127.0.0.1:8010", client=LOCAL)


def _legacy_call(rid: int = 1) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "method": "tools/call",
            "params": {"name": "file_read", "arguments": {}}}


# ---------------------------------------------------------------- 1. OAuth callback / CSP
def test_oauth_callback_escapes_error_and_sets_strict_csp():
    payload = "<script>alert(1)</script>"
    r = _client().get("/ui/oauth/callback", params={"error": payload})
    assert r.status_code == 400
    assert payload not in r.text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in r.text
    csp = r.headers["content-security-policy"]
    assert "default-src 'none'" in csp
    assert "unsafe-inline" not in csp.split("script-src", 1)[1].split(";", 1)[0]


def test_oauth_callback_escapes_exception_text():
    # An unknown state raises inside the exchange; its message must come back escaped too.
    r = _client().get("/ui/oauth/callback", params={"state": "<img src=x onerror=alert(1)>", "code": "c"})
    assert r.status_code == 400
    assert "<img" not in r.text


def test_console_csp_allows_only_the_inline_theme_script_by_hash():
    index = os.path.join(proxy.UI_DIR, "index.html")
    if not os.path.isfile(index):
        pytest.skip("console not built")
    r = _client().get("/ui/")
    assert r.status_code == 200
    csp = r.headers["content-security-policy"]
    script_src = csp.split("script-src", 1)[1].split(";", 1)[0]
    assert "'unsafe-inline'" not in script_src
    assert "frame-ancestors 'none'" in csp
    with open(index, encoding="utf-8") as fh:
        blocks = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", fh.read(), re.S | re.I)
    for block in blocks:
        digest = base64.b64encode(hashlib.sha256(block.encode("utf-8")).digest()).decode()
        assert f"'sha256-{digest}'" in script_src


# ---------------------------------------------------------------- 2. modern clientInfo impersonation
def test_modern_clientinfo_cannot_claim_a_protected_agent():
    proxy._agents.upsert_agent("indexer")
    proxy._agents.mint_token("indexer")
    ver = mcp_protocol.MODERN_VERSIONS[0]
    r = _client().post("/mcp", headers={"MCP-Protocol-Version": ver, "Mcp-Method": "tools/call",
                                        "Mcp-Name": "file_read"}, json={
        "jsonrpc": "2.0", "id": 2, "method": "tools/call",
        "params": {"name": "file_read", "arguments": {}, "_meta": {
            mcp_protocol.META_PROTOCOL_VERSION: ver,
            mcp_protocol.META_CLIENT_CAPS: {},
            mcp_protocol.META_CLIENT_INFO: {"name": "indexer", "version": "1"},
        }},
    })
    assert r.status_code == 401
    assert not proxy._calls


def test_modern_clientinfo_with_valid_token_is_accepted():
    proxy._agents.upsert_agent("indexer")
    tok = proxy._agents.mint_token("indexer")["token"]
    ver = mcp_protocol.MODERN_VERSIONS[0]
    r = _client().post("/mcp", headers={"MCP-Protocol-Version": ver, "Mcp-Method": "tools/call",
                                        "Mcp-Name": "file_read", "X-Agent-Token": tok}, json={
        "jsonrpc": "2.0", "id": 3, "method": "tools/call",
        "params": {"name": "file_read", "arguments": {}, "_meta": {
            mcp_protocol.META_PROTOCOL_VERSION: ver,
            mcp_protocol.META_CLIENT_CAPS: {},
            mcp_protocol.META_CLIENT_INFO: {"name": "indexer", "version": "1"},
        }},
    })
    assert r.status_code == 200
    assert proxy._calls[-1]["agent"] == "indexer"
    assert proxy._calls[-1]["identity_verified"] is True


# ---------------------------------------------------------------- 3. stray bearer on an open gateway
def test_unrelated_bearer_is_ignored_when_agent_auth_is_off():
    r = _client().post("/mcp", headers={"Authorization": "Bearer some-upstream-token"}, json=_legacy_call())
    assert r.status_code == 200
    assert proxy._calls[-1]["identity_verified"] is False


def test_bearer_that_is_an_agent_token_still_authenticates():
    proxy._agents.upsert_agent("ci")
    tok = proxy._agents.mint_token("ci")["token"]
    r = _client().post("/mcp", headers={"Authorization": f"Bearer {tok}"}, json=_legacy_call())
    assert r.status_code == 200
    assert proxy._calls[-1]["agent"] == "ci"
    assert proxy._calls[-1]["identity_verified"] is True


def test_invalid_bearer_is_refused_when_agent_auth_is_required():
    proxy._agents.set_require_auth(True)
    r = _client().post("/mcp", headers={"Authorization": "Bearer nope"}, json=_legacy_call())
    assert r.status_code == 401


def test_stray_bearer_does_not_bypass_protected_name_check():
    proxy._agents.upsert_agent("indexer")
    proxy._agents.mint_token("indexer")
    r = _client().post("/mcp", headers={"Authorization": "Bearer unrelated", "X-Agent-Name": "indexer"},
                       json=_legacy_call())
    assert r.status_code == 401
