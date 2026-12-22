"""Tests for Phase 4: Runtime Agent Identity Registry & token lifecycle."""
from __future__ import annotations

import json
import os
import stat

import pytest
from fastapi.testclient import TestClient

from mcpqos.dataplane import proxy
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
def _clean(tmp_path, monkeypatch):
    for k in ("MCPQOS_AGENT_TOKENS", "MCPQOS_AGENT_SIGNING_KEY", "MCPQOS_ADMIN_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(proxy, "_agents", AgentRegistry(str(tmp_path / "agents.json")))
    monkeypatch.setattr(proxy, "_client", _FakeHttpClient())
    monkeypatch.setattr(proxy, "_trace", _Trace())
    proxy._calls.clear()


def test_mint_verify_impersonation_and_revoke(tmp_path):
    apath = tmp_path / "agents.json"
    reg = AgentRegistry(str(apath))
    reg.upsert_agent("claude-prod", description="Primary IDE agent", default_tier="interactive")
    minted = reg.mint_token("claude-prod", label="laptop")
    token = minted["token"]
    assert token.startswith("mqs_ag_")
    assert stat.S_IMODE(os.stat(apath).st_mode) == 0o600

    # Plaintext token is not stored on disk and not returned by snapshot
    disk = apath.read_text()
    assert token not in disk
    assert token not in json.dumps(reg.snapshot())

    assert reg.verify_token(token) == "claude-prod"
    assert reg.revoke_token("claude-prod", minted["token_id"]) is True
    assert reg.verify_token(token) is None


def test_runtime_agent_auth_endpoints_and_call_verification():
    tc = TestClient(proxy.app, base_url="http://127.0.0.1:8010", client=LOCAL)

    r_reg = tc.post("/control/agents", json={"agent_id": "codex-ci", "description": "CI runner", "default_tier": "batch"})
    assert r_reg.status_code == 200

    r_mint = tc.post("/control/agents/codex-ci/tokens", json={"label": "ci-1"})
    assert r_mint.status_code == 200
    tok = r_mint.json()["token"]
    tok_id = r_mint.json()["token_id"]

    # Unauthenticated caller claiming registered agent name is refused
    r_unauth = tc.post("/mcp", headers={"X-Agent-Name": "codex-ci"}, json={
        "jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "file_read", "arguments": {}},
    })
    assert r_unauth.status_code == 401

    # Valid token authenticates and sets identity_verified=True
    r_ok = tc.post("/mcp", headers={"X-Agent-Token": tok}, json={
        "jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "file_read", "arguments": {}},
    })
    assert r_ok.status_code == 200
    call = tc.get("/control/calls").json()["calls"][0]
    assert call["agent"] == "codex-ci"
    assert call["identity_verified"] is True

    # Open unverified client works when require_auth=False, marked identity_verified=False
    r_open = tc.post("/mcp", headers={"X-Agent-Name": "dev-scratch"}, json={
        "jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "file_read", "arguments": {}},
    })
    assert r_open.status_code == 200
    assert tc.get("/control/calls").json()["calls"][0]["identity_verified"] is False

    # Enable strict mode -> unauthenticated caller rejected
    assert tc.post("/control/agents/config", json={"require_auth": True}).status_code == 200
    assert tc.post("/mcp", headers={"X-Agent-Name": "dev-scratch"}, json={
        "jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "file_read", "arguments": {}},
    }).status_code == 401

    # Revoke token -> previously valid token rejected
    assert tc.post(f"/control/agents/codex-ci/tokens/{tok_id}/revoke").status_code == 200
    assert tc.post("/mcp", headers={"X-Agent-Token": tok}, json={
        "jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "file_read", "arguments": {}},
    }).status_code == 401
