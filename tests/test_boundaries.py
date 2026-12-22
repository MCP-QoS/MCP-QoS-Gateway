"""Tests for explicit product/research boundaries:
- `mcp-qos serve` starts only the gateway unless `--demo` is passed;
- `lab.server` separates product-facing routes (`product_router` / `product_app`) from
  research-only routes (`research_router`, gated by `MCPQOS_LAB_RESEARCH`)."""
from __future__ import annotations

import json
import subprocess

from fastapi.testclient import TestClient

from lab import server as lab
from mcpqos.cli import main as cli_main
from mcpqos.dataplane import proxy

LOCAL = ("127.0.0.1", 50000)


def test_serve_starts_only_gateway_without_demo_flag(monkeypatch):
    spawned: list[tuple[str, list[str], dict | None]] = []

    class _FakeProc:
        pid = 12345

        def poll(self):
            return None

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

    def fake_popen(argv, cwd=None, env=None, **kw):
        spawned.append((cwd, list(argv), env))
        return _FakeProc()

    class _StopLoop(BaseException):
        pass

    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    monkeypatch.setattr(cli_main, "_wait_healthy", lambda base: {"status": "ok"})
    monkeypatch.setattr(cli_main, "_admin",
                        lambda *a, **kw: type("R", (), {"json": lambda self: {"upstreams": []}})())
    monkeypatch.setattr(cli_main.time, "sleep", lambda s: (_ for _ in ()).throw(_StopLoop()))

    try:
        cli_main.main(["serve", "--no-controller"])
    except _StopLoop:
        pass

    mods = [" ".join(argv) for _, argv, _ in spawned]
    assert len(mods) == 1
    assert "mcpqos.dataplane.proxy:app" in mods[0]
    assert not any("reference_server" in m for m in mods)
    assert spawned[0][2]["MCP_SERVER_URL"] == ""


def test_serve_demo_flag_starts_reference_server(monkeypatch):
    spawned: list[list[str]] = []

    class _FakeProc:
        pid = 12345

        def poll(self):
            return None

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

    monkeypatch.setattr(subprocess, "Popen", lambda argv, **kw: (spawned.append(list(argv)), _FakeProc())[1])
    monkeypatch.setattr(cli_main, "_wait_healthy", lambda base: {"status": "ok"})
    monkeypatch.setattr(cli_main, "_admin",
                        lambda *a, **kw: type("R", (), {"json": lambda self: {"upstreams": []}})())
    calls = {"n": 0}

    def fake_sleep(_s):
        calls["n"] += 1
        if calls["n"] >= 2:
            raise SystemExit(0)

    monkeypatch.setattr(cli_main.time, "sleep", fake_sleep)

    try:
        cli_main.main(["serve", "--demo", "--no-controller"])
    except SystemExit:
        pass

    mods = [" ".join(a) for a in spawned]
    assert any("mcpqos.mcp_servers.reference_server:app" in m for m in mods)
    assert any("mcpqos.dataplane.proxy:app" in m for m in mods)


def test_gateway_with_no_target_and_no_upstreams_returns_clean_rpc_error(monkeypatch):
    monkeypatch.setattr(proxy, "MCP_SERVER_URL", "")
    monkeypatch.setattr(proxy, "_trace", type("T", (), {"write": lambda self, s: None})())
    tc = TestClient(proxy.app, base_url="http://127.0.0.1:8010", client=LOCAL)

    ups = tc.get("/control/upstreams").json()
    assert ups["legacy_target"] is None
    assert tc.get("/control/diagnostics").json()["legacy_target"] is None

    tl = tc.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    assert tl.status_code == 200
    assert tl.json()["result"]["tools"] == []

    tc_call = tc.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                    "params": {"name": "file_read", "arguments": {}}})
    assert tc_call.status_code == 200
    assert "no upstream server configured" in tc_call.json()["error"]["message"]


def _all_paths(fastapi_app) -> set[str]:
    out: set[str] = set()
    for r in fastapi_app.routes:
        if hasattr(r, "original_router"):
            out |= _all_paths(r.original_router)
        elif hasattr(r, "path"):
            out.add(r.path)
    return out


def test_lab_separates_product_and_research_route_boundaries(monkeypatch):
    # Full Lab app includes both product and research boundaries
    full = TestClient(lab.app, base_url="http://127.0.0.1:8100", client=LOCAL)
    b_full = full.get("/api/boundaries").json()
    assert b_full["research_enabled"] is True
    assert set(b_full["product_routes"]) == set(lab.PRODUCT_ROUTES)
    assert set(b_full["research_routes"]) == set(lab.RESEARCH_ROUTES)
    assert set(lab.PRODUCT_ROUTES).isdisjoint(set(lab.RESEARCH_ROUTES))

    full_paths = _all_paths(lab.app)
    assert set(lab.PRODUCT_ROUTES) <= full_paths
    assert set(lab.RESEARCH_ROUTES) <= full_paths

    # Product-only boundary app omits all research routes and mounts
    prod_only = lab.create_app(include_research=False)
    prod_paths = _all_paths(prod_only)
    assert set(lab.PRODUCT_ROUTES) <= prod_paths
    assert set(lab.RESEARCH_ROUTES).isdisjoint(prod_paths)
    assert "/paper/figures" not in prod_paths

    prod_client = TestClient(prod_only, base_url="http://127.0.0.1:8100", client=LOCAL)
    assert prod_client.get("/api/boundaries").json()["research_enabled"] is False
    assert prod_client.post("/api/stack/start", json={}).status_code in (404, 405)
    assert prod_client.get("/api/results").status_code == 404
    assert prod_client.get("/api/figures").status_code == 404
    assert prod_client.get("/api/traces").status_code == 404

    # Env flag MCPQOS_LAB_RESEARCH=0 builds the product-only boundary app
    monkeypatch.setenv("MCPQOS_LAB_RESEARCH", "0")
    env_app = lab.create_app()
    assert _all_paths(env_app).isdisjoint(set(lab.RESEARCH_ROUTES))
