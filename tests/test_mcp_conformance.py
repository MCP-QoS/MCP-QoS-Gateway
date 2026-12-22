"""Protocol conformance tests for dual-era MCP gateway behavior (tools-focused scope)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from mcpqos.dataplane import mcp_protocol, proxy
from mcpqos.dataplane.upstreams import Upstream, UpstreamRegistry

LOCAL = ("127.0.0.1", 50000)


class _Trace:
    def write(self, sample):
        pass


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setattr(proxy, "_registry", UpstreamRegistry())
    monkeypatch.setattr(proxy, "_trace", _Trace())
    proxy._sessions.clear()


def test_legacy_initialize_advertises_honest_tools_capabilities_and_session():
    tc = TestClient(proxy.app, base_url="http://127.0.0.1:8010", client=LOCAL)
    r = tc.post("/mcp", json={
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "cursor", "version": "0.50"}},
    })
    assert r.status_code == 200
    assert r.headers.get("mcp-session-id")
    res = r.json()["result"]
    assert res["protocolVersion"] == "2024-11-05"
    assert "tools" in res["capabilities"]
    assert "resources" not in res["capabilities"]
    assert "prompts" not in res["capabilities"]


def test_modern_discover_and_tools_list_aggregation_with_namespacing():
    u1 = Upstream(id="u1", name="fs", transport="http", target="http://127.0.0.1:9001/mcp", status="ready",
                  tools=[{"name": "search", "description": "fs search"}])
    u2 = Upstream(id="u2", name="github", transport="http", target="http://127.0.0.1:9002/mcp", status="ready",
                  tools=[{"name": "search", "description": "github search"}])
    proxy._registry._ups = {"u1": u1, "u2": u2}
    proxy._registry._rebuild_routes()

    tc = TestClient(proxy.app, base_url="http://127.0.0.1:8010", client=LOCAL)
    ver = mcp_protocol.MODERN_VERSIONS[0]

    r_disc = tc.post("/mcp", headers={
        "MCP-Protocol-Version": ver, "Mcp-Method": "server/discover",
    }, json={
        "jsonrpc": "2.0", "id": 1, "method": "server/discover",
        "params": {"_meta": {
            mcp_protocol.META_PROTOCOL_VERSION: ver,
            mcp_protocol.META_CLIENT_CAPS: {},
        }},
    })
    assert r_disc.status_code == 200
    assert r_disc.json()["result"]["resultType"] == "complete"
    assert "tools" in r_disc.json()["result"]["capabilities"]

    r_list = tc.post("/mcp", headers={
        "MCP-Protocol-Version": ver, "Mcp-Method": "tools/list",
    }, json={
        "jsonrpc": "2.0", "id": 2, "method": "tools/list",
        "params": {"_meta": {
            mcp_protocol.META_PROTOCOL_VERSION: ver,
            mcp_protocol.META_CLIENT_CAPS: {},
        }},
    })
    assert r_list.status_code == 200
    names = [t["name"] for t in r_list.json()["result"]["tools"]]
    assert names == ["search", "github__search"]
    assert all("_upstream" not in t for t in r_list.json()["result"]["tools"])


def test_modern_header_mismatch_and_disallowed_origin_rejected():
    tc = TestClient(proxy.app, base_url="http://127.0.0.1:8010", client=LOCAL)
    ver = mcp_protocol.MODERN_VERSIONS[0]

    r_origin = tc.post("/mcp", headers={"Origin": "https://evil.example"}, json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert r_origin.status_code == 403

    r_bad = tc.post("/mcp", headers={
        "MCP-Protocol-Version": ver, "Mcp-Method": "tools/list",
    }, json={
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "file_read", "_meta": {
            mcp_protocol.META_PROTOCOL_VERSION: ver,
            mcp_protocol.META_CLIENT_CAPS: {},
        }},
    })
    assert r_bad.status_code == 400
    assert r_bad.json()["error"]["code"] == mcp_protocol.HEADER_MISMATCH
