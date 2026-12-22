"""Tests for P1 features: trace correlation, OTLP payload, SLO alerts, SQLite history, Tool Explorer."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from mcpqos.dataplane import proxy
from mcpqos.dataplane.alerts import AlertEngine
from mcpqos.dataplane.otel import OtlpExporter
from mcpqos.dataplane.storage import HistoryStore
from mcpqos.dataplane.upstreams import Upstream, UpstreamRegistry

LOCAL = ("127.0.0.1", 50000)


class _FakeHttp:
    def __init__(self):
        self.seen_headers = []

    async def post(self, url: str, content: bytes = b"", json: dict | None = None, headers: dict | None = None):
        self.seen_headers.append(headers or {})
        req = json if json is not None else __import__("json").loads(content)

        class _R:
            status_code = 200
            headers = {"content-type": "application/json"}
            def json(self):
                return {"jsonrpc": "2.0", "id": req.get("id"), "result": {"ok": True, "server_exec_ms": 3.5}}
        return _R()


class _Trace:
    def write(self, sample):
        pass


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(proxy, "_client", _FakeHttp())
    monkeypatch.setattr(proxy, "_trace", _Trace())
    monkeypatch.setattr(proxy, "_alerts", AlertEngine(str(tmp_path / "alerts.json")))
    monkeypatch.setattr(proxy, "_otel", OtlpExporter())
    hs = HistoryStore(str(tmp_path / "history.db"), enabled=True, retention_hours=24.0)
    monkeypatch.setattr(proxy, "_history", hs)
    monkeypatch.setattr(proxy, "_registry", UpstreamRegistry())
    proxy._calls.clear()
    proxy._window.clear()
    proxy._config_events.clear()
    yield
    hs.close()


def test_traceparent_recorded_and_otel_span_built():
    tc = TestClient(proxy.app, base_url="http://127.0.0.1:8010", client=LOCAL)
    assert tc.post("/control/observability", json={
        "otel": {"endpoint": "http://127.0.0.1:4318", "service_name": "mcpqos-test"},
    }).status_code in (200, 400, 403)  # SSRF check blocks private host by default unless allowed

    tp = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
    r = tc.post("/mcp", headers={
        "MCP-Protocol-Version": "2026-07-28",
        "Mcp-Method": "tools/call",
        "Mcp-Name": "file_read",
        "X-Agent-Tier": "interactive",
    }, json={
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {
            "name": "file_read", "arguments": {},
            "_meta": {
                "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                "io.modelcontextprotocol/clientCapabilities": {},
                "traceparent": tp,
            },
        },
    })
    assert r.status_code == 200
    calls = tc.get("/control/calls", params={"trace_id": "4bf92f3577b34da6a3ce929d0e0e4736"}).json()["calls"]
    assert len(calls) == 1
    assert calls[0]["trace_id"] == "4bf92f3577b34da6a3ce929d0e0e4736"
    assert calls[0]["parent_span_id"] == "00f067aa0ba902b7"
    assert calls[0]["protocol_era"] == "modern"

    # SQLite history persisted the same call
    persisted = proxy._history.load_recent(limit=10)
    assert len(persisted) == 1
    assert persisted[0]["trace_id"] == "4bf92f3577b34da6a3ce929d0e0e4736"
    hist = tc.get("/control/metrics/history", params={"since_hours": 1, "bucket_s": 60}).json()
    assert hist["history"]["stored_calls"] == 1
    assert len(hist["buckets"]) >= 1

    # Direct OtlpExporter payload build check
    exporter = OtlpExporter()
    exporter._endpoint = "https://otel.example.com"
    exporter.record_call_span(calls[0], start_ns=1000, end_ns=2000)
    payload = exporter.build_payload(list(exporter._queue))
    span = payload["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
    assert span["traceId"] == "4bf92f3577b34da6a3ce929d0e0e4736"
    assert span["parentSpanId"] == "00f067aa0ba902b7"


def test_alerts_slo_breach_ack_and_ssrf_webhook():
    tc = TestClient(proxy.app, base_url="http://127.0.0.1:8010", client=LOCAL)
    # Webhook SSRF validation blocks loopback/metadata URLs by default
    r_bad = tc.put("/control/alerts/rules", json={"webhook_url": "http://169.254.169.254/hook"})
    assert r_bad.status_code == 403

    assert tc.put("/control/alerts/rules", json={"interactive_p95_ms": 10.0, "tool_drift": True}).status_code == 200
    now = time.time()
    proxy._window.append((now, "interactive", "postgres", 150.0, 20.0, 130.0, 125.0, True))
    proxy._registry._ups["u1"] = Upstream(id="u1", name="srv", transport="http", target="http://1.2.3.4/mcp", status="ready", drift=True)

    snap = tc.get("/control/alerts").json()
    assert snap["firing_count"] == 2
    assert snap["slo"]["compliant"] is False
    aid = snap["active"][0]["id"]

    ack = tc.post(f"/control/alerts/{aid}/ack").json()
    assert ack["acknowledged_count"] == 1


def test_tool_explorer_catalog_and_destructive_confirmation():
    u = Upstream(id="u1", name="fs", transport="http", target="http://127.0.0.1:9100/mcp", status="ready",
                 tools=[{"name": "write_file", "description": "Write file", "annotations": {"destructiveHint": True}},
                        {"name": "read_file", "description": "Read file", "annotations": {"readOnlyHint": True}}])
    proxy._registry._ups["u1"] = u
    proxy._registry._rebuild_routes()

    async def _fake_fwd(owner, body, real_name, traceparent=None):
        return {"jsonrpc": "2.0", "id": body.get("id"), "result": {"content": [{"type": "text", "text": "done"}], "server_exec_ms": 1.0}}, 200
    proxy._registry.forward = _fake_fwd

    tc = TestClient(proxy.app, base_url="http://127.0.0.1:8010", client=LOCAL)
    cat = tc.get("/control/tools").json()
    assert cat["n"] == 2

    # Destructive tool without confirm=True returns 409
    r_need_confirm = tc.post("/control/tools/test", json={"tool": "write_file", "arguments": {"path": "x"}})
    assert r_need_confirm.status_code == 409
    assert r_need_confirm.json()["requires_confirmation"] is True

    # With confirm=True executes cleanly and creates a trace
    r_ok = tc.post("/control/tools/test", json={"tool": "write_file", "arguments": {"path": "x"}, "confirm": True})
    assert r_ok.status_code == 200
    assert r_ok.json()["trace"]["tool"] == "write_file"


def test_config_event_coalescing_reduces_noise():
    tc = TestClient(proxy.app, base_url="http://127.0.0.1:8010", client=LOCAL)
    for _ in range(4):
        assert tc.post("/control/config", json={"caps": {"postgres": 8}, "weights": {"interactive": 8}}).status_code == 200
    events = [e for e in tc.get("/control/events").json()["events"] if e["event"] == "config"]
    assert len(events) == 1
    assert events[0]["repeat_count"] == 4
