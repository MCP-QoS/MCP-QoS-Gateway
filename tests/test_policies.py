"""Tests for Phase 1: Backend & Tool Policies (generic MCP server isolation & overrides)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from mcpqos.dataplane import classifier, proxy
from mcpqos.dataplane.policies import PolicyStore, default_backend_for_upstream
from mcpqos.dataplane.upstreams import Upstream, UpstreamRegistry

LOCAL = ("127.0.0.1", 50000)


class _Trace:
    def write(self, sample):
        pass


class _FakeHttpClient:
    async def post(self, url: str, content: bytes = b"", json: dict | None = None, headers: dict | None = None):
        req = json if json is not None else __import__("json").loads(content)

        class _R:
            status_code = 200
            headers = {"content-type": "application/json"}
            content = __import__("json").dumps({
                "jsonrpc": "2.0", "id": req.get("id"),
                "result": {"content": [{"type": "text", "text": "ok"}], "server_exec_ms": 1.0},
            }).encode()
            text = content.decode()

            def json(self):
                return __import__("json").loads(self.content)

        return _R()


@pytest.fixture(autouse=True)
def _isolate_policies(tmp_path, monkeypatch):
    monkeypatch.setattr(proxy, "_policies", PolicyStore(str(tmp_path / "policies.json")))
    monkeypatch.setattr(proxy, "_registry", UpstreamRegistry())
    monkeypatch.setattr(proxy, "_client", _FakeHttpClient())
    monkeypatch.setattr(proxy, "_trace", _Trace())
    monkeypatch.setattr(proxy, "_qos_enabled", False)
    proxy._calls.clear()
    proxy._window.clear()
    proxy._assignments._bindings.clear()
    proxy._assignments.set_config(enforce=False, agent_defaults={})


def test_unknown_and_namespaced_tools_isolate_by_upstream():
    store = PolicyStore("/dev/null")
    base = classifier.classify({}, {"params": {"name": "search_repositories", "arguments": {}}})
    assert base.backend_id == "unknown"

    resolved_gh, src_gh = store.resolve(base, upstream_name="GitHub MCP", real_tool="search_repositories")
    resolved_slack, _ = store.resolve(base, upstream_name="Slack MCP", real_tool="search_repositories")
    assert resolved_gh.backend_id == default_backend_for_upstream("GitHub MCP")
    assert resolved_slack.backend_id == default_backend_for_upstream("Slack MCP")
    assert resolved_gh.backend_id != resolved_slack.backend_id
    assert src_gh == "auto"


def test_mcp_annotations_infer_effect_class():
    store = PolicyStore("/dev/null")
    base = classifier.classify({}, {"params": {"name": "delete_issue", "arguments": {"id": 1}}})
    cls, _ = store.resolve(
        base,
        upstream_name="github",
        tool_meta={"name": "delete_issue", "annotations": {"destructiveHint": True}},
    )
    assert cls.effect_class == "WRITE"
    assert cls.dedup_key is None

    cls_ext, _ = store.resolve(
        base,
        upstream_name="github",
        tool_meta={"name": "fetch_url", "annotations": {"openWorldHint": True, "readOnlyHint": False}},
    )
    assert cls_ext.effect_class == "EXTERNAL"


def test_shared_backend_group_and_tool_override_precedence(tmp_path):
    p = str(tmp_path / "policies.json")
    store = PolicyStore(p)
    store.set_upstream_policy("pg-primary", {"backend_id": "shared-pg", "admission_cap": 6, "default_tier": "batch"})
    store.set_upstream_policy("pg-analytics", {"backend_id": "shared-pg", "admission_cap": 6})
    store.set_tool_policy("pg-analytics__heavy_report", {"backend_id": "analytics-heavy", "cost_class": "L", "default_tier": "background"})

    store2 = PolicyStore(p)
    store2.load()
    assert store2.configured_caps()["shared-pg"] == 6

    base_prim = classifier.classify({}, {"params": {"name": "run_sql", "arguments": {}}})
    eff_prim, src_prim = store2.resolve(base_prim, explicit_header_tier=None, upstream_name="pg-primary", real_tool="run_sql")
    assert eff_prim.backend_id == "shared-pg"
    assert eff_prim.tier == "batch"
    assert src_prim == "upstream"

    # Explicit header overrides policy default_tier (bindings still override headers in proxy)
    eff_hdr, _ = store2.resolve(base_prim, explicit_header_tier="interactive", upstream_name="pg-primary", real_tool="run_sql")
    assert eff_hdr.tier == "interactive"

    base_ov = classifier.classify({}, {"params": {"name": "pg-analytics__heavy_report", "arguments": {}}})
    eff_ov, src_ov = store2.resolve(base_ov, explicit_header_tier=None, upstream_name="pg-analytics", real_tool="heavy_report")
    assert eff_ov.backend_id == "analytics-heavy"
    assert eff_ov.cost_class == "L"
    assert eff_ov.tier == "background"
    assert src_ov == "override"


def test_policy_api_routes_and_hot_path_routing():
    up = Upstream(id="up_1", name="github", transport="http", target="http://127.0.0.1:9999/mcp",
                  status="ready", tools=[{"name": "search_repositories", "annotations": {"readOnlyHint": True}}])
    proxy._registry._ups[up.id] = up
    proxy._registry._rebuild_routes()

    async def _fake_fwd(owner, body, real_name, traceparent=None):
        return {"jsonrpc": "2.0", "id": body.get("id"), "result": {"content": [], "server_exec_ms": 2.0}}, 200

    proxy._registry.forward = _fake_fwd

    tc = TestClient(proxy.app, base_url="http://127.0.0.1:8010", client=LOCAL)
    r = tc.put("/control/policies/upstream/github", json={"backend_id": "github-api", "admission_cap": 4, "default_tier": "batch"})
    assert r.status_code == 200
    assert r.json()["effective_caps"]["github-api"] == 4
    assert r.json()["gates"]["github-api"]["capacity"] == 4

    # Headerless call uses upstream policy default_tier & backend_id
    call_r = tc.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                   "params": {"name": "search_repositories", "arguments": {"q": "mcp"}}})
    assert call_r.status_code == 200
    calls = tc.get("/control/calls").json()["calls"]
    assert calls[0]["backend"] == "github-api"
    assert calls[0]["tier"] == "batch"
    assert calls[0]["policy_source"] == "upstream"
