"""Unit tests for dataplane.proxy — the tools/call hot path's failure accounting."""
from __future__ import annotations

import httpx
from fastapi.testclient import TestClient

from dataplane import proxy

CALL = {"jsonrpc": "2.0", "id": 7, "method": "tools/call",
        "params": {"name": "db_query_simple", "arguments": {}}}


class _FailingClient:
    async def post(self, *a, **kw):
        raise httpx.ReadTimeout("upstream took too long")


class _Trace:
    def __init__(self):
        self.rows = []

    def write(self, sample):
        self.rows.append(sample)


def _setup(monkeypatch, client):
    trace = _Trace()
    monkeypatch.setattr(proxy, "_client", client)
    monkeypatch.setattr(proxy, "_trace", trace)
    monkeypatch.setattr(proxy, "_qos_enabled", False)
    proxy._window.clear()
    # No lifespan (no `with`): nothing is written to disk.
    # A local caller, as the controllers are: the control API refuses anything else.
    return TestClient(proxy.app, base_url="http://127.0.0.1:8010",
                      client=("127.0.0.1", 50000)), trace


def test_upstream_failure_is_recorded_not_dropped(monkeypatch):
    tc, trace = _setup(monkeypatch, _FailingClient())
    r = tc.post("/mcp", json=CALL, headers={"X-Agent-Tier": "interactive"})
    assert r.status_code == 502
    body = r.json()
    assert body["id"] == 7 and body["error"]["code"] == -32603
    # The failure is visible to the controller's telemetry and to the trace.
    assert len(proxy._window) == 1
    row = proxy._window[0]
    assert row[1] == "interactive" and row[2] == "postgres" and row[-1] is False
    assert len(trace.rows) == 1 and trace.rows[0].ok is False
    state = tc.get("/control/state").json()
    assert state["per_tier"]["interactive"]["ok_frac"] == 0.0


def test_upstream_failure_releases_gate(monkeypatch):
    tc, _ = _setup(monkeypatch, _FailingClient())
    monkeypatch.setattr(proxy, "_qos_enabled", True)
    for _ in range(3):
        assert tc.post("/mcp", json=CALL).status_code == 502
    gate = proxy._sched.snapshot()["postgres"]
    assert gate["in_flight"] == 0 and gate["waiting"] == 0
