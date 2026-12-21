"""Access control for the management API, the Lab server and upstream registration
(dataplane/admin_guard.py)."""
from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import Headers

from dataplane import admin_guard, proxy
from dataplane.upstreams import UpstreamRegistry

LOCAL = ("127.0.0.1", 50000)
REMOTE = ("203.0.113.9", 50000)
TOKEN = "s3cret-token-for-tests"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for k in ("MCPQOS_ADMIN_TOKEN", "MCPQOS_ADMIN_LOOPBACK", "MCPQOS_ALLOWED_ORIGINS",
              "MCPQOS_STDIO_ALLOWLIST", "MCPQOS_UPSTREAM_ALLOW_PRIVATE",
              "MCPQOS_UPSTREAM_ALLOW_HOSTS"):
        monkeypatch.delenv(k, raising=False)


def _check(client, **hdrs):
    h = {"host": "127.0.0.1:8010", **{k.replace("_", "-"): v for k, v in hdrs.items()}}
    return admin_guard.check(client, Headers(h))


# ----------------------------------------------------------------------- decision rule
def test_local_caller_without_token_is_allowed():
    assert _check("127.0.0.1") is None
    assert _check("::1", host="localhost:8010") is None


def test_remote_caller_is_refused_without_a_configured_token():
    assert _check("203.0.113.9")[0] == 403


def test_dns_rebinding_is_refused():
    # A rebound page reaches 127.0.0.1 but still names its own host.
    assert _check("127.0.0.1", host="evil.example:8010")[0] == 403


@pytest.mark.parametrize("origin", ["https://evil.example", "null", "http://127.0.0.1.evil.example"])
def test_cross_site_browser_requests_are_refused(origin):
    assert _check("127.0.0.1", origin=origin)[0] == 403


def test_cross_site_fetch_metadata_is_refused():
    assert _check("127.0.0.1", sec_fetch_site="cross-site")[0] == 403
    assert _check("127.0.0.1", sec_fetch_site="same-origin") is None


def test_local_origin_and_listed_origin_are_allowed(monkeypatch):
    assert _check("127.0.0.1", origin="http://localhost:5173") is None
    monkeypatch.setenv("MCPQOS_ALLOWED_ORIGINS", "https://lab.example")
    assert _check("127.0.0.1", origin="https://lab.example") is None


def test_token_admits_remote_callers_and_wrong_token_is_refused(monkeypatch):
    monkeypatch.setenv("MCPQOS_ADMIN_TOKEN", TOKEN)
    assert _check("203.0.113.9", host="gw.example", authorization=f"Bearer {TOKEN}") is None
    assert _check("203.0.113.9", host="gw.example", x_mcpqos_admin_token=TOKEN) is None
    assert _check("203.0.113.9", host="gw.example", authorization="Bearer nope")[0] == 401
    assert _check("203.0.113.9", host="gw.example")[0] == 401
    # A token does not let a web page from another site through.
    assert _check("203.0.113.9", origin="https://evil.example",
                  authorization=f"Bearer {TOKEN}")[0] == 403


def test_token_without_configured_token_is_refused():
    assert _check("127.0.0.1", authorization="Bearer anything")[0] == 401


def test_loopback_exemption_can_be_turned_off(monkeypatch):
    monkeypatch.setenv("MCPQOS_ADMIN_TOKEN", TOKEN)
    monkeypatch.setenv("MCPQOS_ADMIN_LOOPBACK", "0")
    assert _check("127.0.0.1")[0] == 401
    assert _check("127.0.0.1", authorization=f"Bearer {TOKEN}") is None


# ------------------------------------------------------------------- gateway routes
def _client(addr, base="http://127.0.0.1:8010"):
    return TestClient(proxy.app, base_url=base, client=addr)


def test_every_management_route_is_guarded():
    guarded = {r.path for r in proxy.app.routes
               if any(d.dependency is proxy._require_admin for d in getattr(r, "dependencies", []))}
    paths = {r.path for r in proxy.app.routes if hasattr(r, "methods")}
    management = {p for p in paths if p.startswith("/control") or p == "/trust/state"}
    assert management and management <= guarded


def test_gateway_refuses_remote_and_cross_site_control_requests(monkeypatch):
    calls = []

    async def fake_connect(*a, **k):  # must never be reached
        calls.append(a)
        raise AssertionError("connect reached")

    monkeypatch.setattr(proxy._registry, "connect", fake_connect)
    body = {"transport": "stdio", "target": "sh -c id"}
    assert _client(REMOTE).post("/control/upstreams", json=body).status_code == 403
    r = _client(LOCAL).post("/control/upstreams", json=body,
                            headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    r = _client(LOCAL, base="http://evil.example:8010").post("/control/upstreams", json=body)
    assert r.status_code == 403
    assert calls == []


def test_gateway_allows_local_control_and_public_health():
    assert _client(LOCAL).get("/control/upstreams").status_code == 200
    assert _client(REMOTE).get("/healthz").status_code == 200
    assert _client(REMOTE).get("/trust/state").status_code == 403


# ------------------------------------------------------------- stdio upstream launch
def _connect(target, transport="stdio"):
    reg = UpstreamRegistry()
    return asyncio.run(reg.connect("t", transport, target))


def test_stdio_upstreams_are_disabled_by_default(monkeypatch):
    async def boom(*a, **k):
        raise AssertionError("a process was started")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", boom)
    up = _connect("sh -c id")
    assert up.status == "failed" and "disabled" in up.detail


def test_stdio_program_must_be_listed(monkeypatch):
    monkeypatch.setenv("MCPQOS_STDIO_ALLOWLIST", "npx,uvx")
    with pytest.raises(PermissionError):
        admin_guard.stdio_command("sh -c id")
    with pytest.raises(PermissionError):
        admin_guard.stdio_command("/tmp/npx-evil --x")
    assert admin_guard.stdio_command("npx -y '@scope/server' /tmp") == [
        "npx", "-y", "@scope/server", "/tmp"]
    assert admin_guard.stdio_command("/usr/local/bin/npx -y pkg")[0] == "/usr/local/bin/npx"


# --------------------------------------------------------------- http upstream (SSRF)
@pytest.mark.parametrize("url", [
    "http://169.254.169.254/latest/meta-data/", "http://[::ffff:169.254.169.254]/",
    "http://metadata.google.internal/", "http://10.0.0.5:8000/mcp", "http://100.100.100.200/",
    "http://[fe80::1]/", "http://0.0.0.0:8000/"])
def test_internal_upstreams_are_refused(url):
    with pytest.raises(PermissionError):
        admin_guard.check_http_upstream(url)


@pytest.mark.parametrize("url", ["file:///etc/passwd", "gopher://127.0.0.1/", "http:///mcp"])
def test_non_http_upstreams_are_refused(url):
    with pytest.raises(ValueError):
        admin_guard.check_http_upstream(url)


def test_loopback_and_public_upstreams_are_allowed():
    admin_guard.check_http_upstream("http://127.0.0.1:8001/mcp")
    admin_guard.check_http_upstream("http://[::1]:8001/mcp")
    admin_guard.check_http_upstream("https://8.8.8.8/mcp")


def test_private_upstreams_can_be_allowed(monkeypatch):
    monkeypatch.setenv("MCPQOS_UPSTREAM_ALLOW_PRIVATE", "1")
    admin_guard.check_http_upstream("http://10.0.0.5:8000/mcp")
    with pytest.raises(PermissionError):  # metadata stays blocked
        admin_guard.check_http_upstream("http://169.254.169.254/")
    monkeypatch.setenv("MCPQOS_UPSTREAM_ALLOW_HOSTS", "mcp.internal")
    admin_guard.check_http_upstream("http://mcp.internal:9000/mcp")


def test_refused_http_upstream_is_never_contacted(monkeypatch):
    async def boom(*a, **k):
        raise AssertionError("contacted")

    monkeypatch.setattr(UpstreamRegistry, "_http_handshake", boom)
    up = _connect("http://169.254.169.254/", transport="http")
    assert up.status == "failed" and "PermissionError" in up.detail


# ------------------------------------------------------------------------ Lab server
def test_lab_refuses_remote_and_cross_site_requests(monkeypatch):
    from lab import server as lab
    local = TestClient(lab.app, base_url="http://127.0.0.1:8100", client=LOCAL)
    assert TestClient(lab.app, base_url="http://127.0.0.1:8100",
                      client=REMOTE).get("/api/gateway/upstreams").status_code == 403
    assert local.post("/api/stack/stop",
                      headers={"Origin": "https://evil.example"}).status_code == 403
    assert TestClient(lab.app, base_url="http://evil.example:8100",
                      client=LOCAL).post("/api/stack/stop").status_code == 403
    with pytest.raises(Exception):
        with local.websocket_connect("/ws/telemetry", headers={"Origin": "https://evil.example"}):
            pass


def test_lab_scan_applies_the_stdio_allowlist(monkeypatch):
    from lab import server as lab
    local = TestClient(lab.app, base_url="http://127.0.0.1:8100", client=LOCAL)
    for path in ("/api/scan", "/api/mcp/connect"):
        r = local.post(path, json={"source": "stdio", "target": "sh -c id"})
        assert r.status_code == 403 and "disabled" in r.json()["error"]
