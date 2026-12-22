"""Tests for Phase 2: Gateway -> Upstream authentication, secret redaction & OAuth PKCE."""
from __future__ import annotations

import asyncio
import json
import os
import stat
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from mcpqos.dataplane import proxy, upstreams as upstreams_mod
from mcpqos.dataplane.upstream_auth import CredentialStore
from mcpqos.dataplane.upstreams import Upstream, UpstreamRegistry


@pytest.fixture(autouse=True)
def _isolate_gateway_state(tmp_path, monkeypatch):
    monkeypatch.setattr(upstreams_mod, "STATE_PATH", str(tmp_path / "gateway.json"))
    monkeypatch.setattr(proxy, "_registry", UpstreamRegistry(credentials=CredentialStore(str(tmp_path / "creds.json"))))

LOCAL = ("127.0.0.1", 50000)


class _StubHttp:
    def __init__(self, expected_bearer: str | None = None):
        self.expected_bearer = expected_bearer
        self.seen_headers: list[dict] = []

    async def post(self, url: str, json: dict | None = None, data: dict | None = None, headers: dict | None = None, timeout: float = 10.0):
        hdrs = {k.lower(): v for k, v in (headers or {}).items()}
        self.seen_headers.append(hdrs)

        class _Resp:
            def __init__(self, status: int, body: dict):
                self.status_code = status
                self.headers = {"content-type": "application/json", "mcp-session-id": "s-up-1"}
                self._body = body
                self.content = __import__("json").dumps(body).encode()
                self.text = self.content.decode()

            def json(self):
                return self._body

        if url.endswith("/token"):
            return _Resp(200, {"access_token": "oauth-tok-fresh", "refresh_token": "ref-2", "expires_in": 3600})

        if self.expected_bearer and hdrs.get("authorization") != f"Bearer {self.expected_bearer}":
            return _Resp(401, {"error": "unauthorized"})

        method = (json or {}).get("method")
        if method == "tools/list":
            return _Resp(200, {"jsonrpc": "2.0", "id": (json or {}).get("id"), "result": {"tools": [{"name": "ping_tool"}]}})
        return _Resp(200, {"jsonrpc": "2.0", "id": (json or {}).get("id"), "result": {"ok": True}})

    async def get(self, url: str, timeout: float = 10.0):
        class _Resp:
            status_code = 404
            def json(self):
                return {}
        return _Resp()


def test_credential_store_permissions_and_redaction(tmp_path, monkeypatch):
    monkeypatch.setenv("MY_GH_SECRET", "ghp_supersecret123")
    cpath = tmp_path / "credentials.json"
    cs = CredentialStore(str(cpath))
    cs.configure("github", {"auth_type": "bearer", "token": "env:MY_GH_SECRET"})
    cs.configure("internal", {"auth_type": "headers", "headers": {"X-API-Key": "secret-key-xyz"}})

    mode = stat.S_IMODE(os.stat(cpath).st_mode)
    assert mode == 0o600

    pub_gh = cs.public_summary("github")
    assert pub_gh["auth_type"] == "bearer"
    assert pub_gh["status"] == "ready"
    assert pub_gh["env_refs"] == ["MY_GH_SECRET"]
    assert "ghp_supersecret123" not in json.dumps(pub_gh)

    pub_int = cs.public_summary("internal")
    assert pub_int["header_names"] == ["X-API-Key"]
    assert "secret-key-xyz" not in json.dumps(pub_int)

    hdrs = asyncio.run(cs.headers_for("github", _StubHttp()))
    assert hdrs == {"authorization": "Bearer ghp_supersecret123"}


def test_upstream_registry_injects_auth_and_never_leaks_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("MCPQOS_UPSTREAM_ALLOW_PRIVATE", "1")
    monkeypatch.setenv("MCPQOS_UPSTREAM_DNS_RECHECK", "0")
    cs = CredentialStore(str(tmp_path / "creds.json"))
    reg = UpstreamRegistry(credentials=cs)
    stub = _StubHttp(expected_bearer="secret-upstream-tok")
    reg._http = stub

    up = asyncio.run(reg.connect(
        "remote-gh", "http", "http://127.0.0.1:9123/mcp",
        auth={"auth_type": "bearer", "token": "secret-upstream-tok"},
    ))
    assert up.status == "ready"
    assert up.tools == [{"name": "ping_tool"}]
    public_blob = json.dumps(reg.list_public())
    assert "secret-upstream-tok" not in public_blob
    assert '"auth_type": "bearer"' in public_blob


def test_oauth_pkce_flow_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setenv("MCPQOS_UPSTREAM_ALLOW_PRIVATE", "1")
    monkeypatch.setenv("MCPQOS_UPSTREAM_DNS_RECHECK", "0")
    cs = CredentialStore(str(tmp_path / "creds.json"))
    reg = UpstreamRegistry(credentials=cs)
    stub = _StubHttp(expected_bearer="oauth-tok-fresh")
    reg._http = stub
    reg._ups["up_oauth"] = Upstream(id="up_oauth", name="saas", transport="http", target="http://127.0.0.1:9124/mcp", status="ready")
    cs.configure("saas", {
        "auth_type": "oauth2",
        "grant_type": "authorization_code",
        "client_id": "cid-1",
        "authorization_endpoint": "http://127.0.0.1:9124/authorize",
        "token_endpoint": "http://127.0.0.1:9124/token",
        "scopes": ["tools:read"],
    })

    monkeypatch.setattr(proxy, "_registry", reg)
    tc = TestClient(proxy.app, base_url="http://127.0.0.1:8010", client=LOCAL)

    start_r = tc.post("/control/upstreams/up_oauth/oauth/start", json={})
    assert start_r.status_code == 200
    auth_url = start_r.json()["authorization_url"]
    qs = parse_qs(urlparse(auth_url).query)
    assert qs["code_challenge_method"] == ["S256"]
    state = qs["state"][0]

    cb_r = tc.get("/ui/oauth/callback", params={"state": state, "code": "auth-code-99"})
    assert cb_r.status_code == 200
    assert "Authorized" in cb_r.text

    test_r = tc.post("/control/upstreams/up_oauth/test")
    assert test_r.status_code == 200
    assert test_r.json()["ok"] is True
    assert test_r.json()["n_tools"] == 1
