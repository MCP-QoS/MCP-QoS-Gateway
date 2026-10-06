"""MCP Tasks extension (SEP-2663) — Phase 2B, policy-neutral.

Runs on one persistent event loop (httpx + ASGITransport) so background task runners survive
between requests. No lifespan, nothing written to disk.
"""
from __future__ import annotations

import asyncio
import json
import re

import httpx
import pytest

from dataplane import mcp_protocol, proxy, tasks

pytestmark = pytest.mark.asyncio

V = "2026-07-28"
EXT = {"extensions": {tasks.EXTENSION_ID: {}}}


def _meta(caps):
    return {mcp_protocol.META_PROTOCOL_VERSION: V, mcp_protocol.META_CLIENT_CAPS: caps}


def call_body(rid=1, caps=EXT, tool="db_query_simple"):
    return {"jsonrpc": "2.0", "id": rid, "method": "tools/call",
            "params": {"name": tool, "arguments": {}, "_meta": _meta(caps)}}


def task_body(method, task_id, rid=50, caps=EXT, **extra):
    return {"jsonrpc": "2.0", "id": rid, "method": method,
            "params": {"taskId": task_id, "_meta": _meta(caps), **extra}}


def hdrs(method, name):
    h = {"MCP-Protocol-Version": V, "Mcp-Method": method}
    if name is not None:
        h["Mcp-Name"] = name
    return h


class _Upstream:
    def __init__(self, delay=0.0, fail=False):
        self.delay, self.fail, self.calls = delay, fail, 0

    async def post(self, url, content=None, headers=None):
        self.calls += 1
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise httpx.ConnectError("backend down")
        body = json.loads(content)
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body.get("id"),
                                         "result": {"content": [{"type": "text", "text": "ok"}],
                                                    "server_exec_ms": 1.0}})


class _Trace:
    def write(self, sample):
        pass


@pytest.fixture
def setup(monkeypatch):
    def make(delay=0.0, fail=False, mode="always", qos=False):
        up = _Upstream(delay, fail)
        monkeypatch.setattr(proxy, "_client", up)
        monkeypatch.setattr(proxy, "_trace", _Trace())
        monkeypatch.setattr(proxy, "_qos_enabled", qos)
        monkeypatch.setattr(proxy, "_tasks", tasks.TaskStore())
        monkeypatch.setattr(proxy, "_sched", proxy.WFQAdmission())
        monkeypatch.setattr(tasks, "TASK_MODE", mode)
        proxy._window.clear()
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=proxy.app), base_url="http://t")
        return client, up
    return make


async def _create(c, rid=1, caps=EXT):
    r = await c.post("/mcp", json=call_body(rid, caps), headers=hdrs("tools/call", "db_query_simple"))
    assert r.status_code == 200, r.text
    return r.json()["result"]


async def _get(c, task_id, **kw):
    return await c.post("/mcp", json=task_body("tasks/get", task_id, **kw),
                        headers=hdrs("tasks/get", task_id))


async def _wait_status(c, task_id, want, timeout=2.0):
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while loop.time() < end:
        res = (await _get(c, task_id)).json()["result"]
        if res["status"] == want:
            return res
        await asyncio.sleep(0.01)
    raise AssertionError(f"task never reached {want!r}: {res}")


# ── opt-in invariant ──────────────────────────────────────────────────────────

async def test_no_opt_in_gets_ordinary_result_even_in_always_mode(setup):
    c, _ = setup(mode="always")
    async with c:
        res = await _create(c, caps={})
    assert res["resultType"] == "complete" and "taskId" not in res


async def test_opt_in_with_default_off_mode_gets_ordinary_result(setup):
    c, _ = setup(mode="off")
    async with c:
        res = await _create(c)
    assert res["resultType"] == "complete" and "taskId" not in res


async def test_opt_in_in_always_mode_gets_task_handle(setup):
    c, _ = setup(delay=0.05)
    async with c:
        res = await _create(c)
    assert res["resultType"] == "task" and res["status"] == "working"
    assert re.fullmatch(r"[0-9a-f]{32}", res["taskId"])           # 128-bit bearer id
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", res["createdAt"])
    assert isinstance(res["ttlMs"], int) and isinstance(res["pollIntervalMs"], int)


# ── lifecycle ─────────────────────────────────────────────────────────────────

async def test_task_is_durable_on_return_and_completes_with_inline_result(setup):
    c, up = setup(delay=0.05)
    async with c:
        tid = (await _create(c))["taskId"]
        first = (await _get(c, tid)).json()["result"]            # resolves immediately
        assert first["resultType"] == "complete" and first["status"] == "working"
        done = await _wait_status(c, tid, "completed")
    assert done["result"]["content"][0]["text"] == "ok"
    assert up.calls == 1
    assert len(proxy._window) == 1 and proxy._window[-1][-1] is True   # telemetry recorded


async def test_upstream_failure_yields_failed_task_with_jsonrpc_error(setup):
    c, _ = setup(fail=True)
    async with c:
        tid = (await _create(c))["taskId"]
        res = await _wait_status(c, tid, "failed")
    assert res["error"]["code"] == -32603 and "result" not in res


async def test_cancel_running_task_releases_admission_slot(setup):
    c, _ = setup(delay=5.0, qos=True)
    async with c:
        tid = (await _create(c))["taskId"]
        await asyncio.sleep(0.05)
        assert proxy._sched.snapshot()["postgres"]["in_flight"] == 1
        r = await c.post("/mcp", json=task_body("tasks/cancel", tid), headers=hdrs("tasks/cancel", tid))
        assert r.json()["result"] == {"resultType": "complete"}
        await _wait_status(c, tid, "cancelled")
    assert proxy._sched.snapshot()["postgres"]["in_flight"] == 0


async def test_cancel_completed_task_is_acked_and_stays_completed(setup):
    c, _ = setup()
    async with c:
        tid = (await _create(c))["taskId"]
        await _wait_status(c, tid, "completed")
        r = await c.post("/mcp", json=task_body("tasks/cancel", tid), headers=hdrs("tasks/cancel", tid))
        assert r.json()["result"]["resultType"] == "complete"
        assert (await _get(c, tid)).json()["result"]["status"] == "completed"


async def test_task_expires_after_ttl(setup, monkeypatch):
    monkeypatch.setattr(tasks, "TTL_MS", 50)
    c, _ = setup()
    async with c:
        tid = (await _create(c))["taskId"]
        await asyncio.sleep(0.1)
        r = await _get(c, tid)
    assert r.json()["error"]["code"] == mcp_protocol.INVALID_PARAMS


# ── tasks/* request validation ───────────────────────────────────────────────

async def test_unknown_task_id_is_not_found(setup):
    c, _ = setup()
    async with c:
        r = await _get(c, "0" * 32)
    assert r.json()["error"] == {"code": -32602, "message": "Failed to retrieve task: Task not found"}


async def test_tasks_get_without_opt_in_is_missing_capability(setup):
    c, _ = setup()
    async with c:
        tid = (await _create(c))["taskId"]
        r = await _get(c, tid, caps={})
    assert r.status_code == 400
    err = r.json()["error"]
    assert err["code"] == mcp_protocol.MISSING_REQUIRED_CLIENT_CAPABILITY
    assert tasks.EXTENSION_ID in err["data"]["requiredCapabilities"]["extensions"]


async def test_tasks_get_mcp_name_must_equal_task_id(setup):
    c, _ = setup()
    async with c:
        tid = (await _create(c))["taskId"]
        r = await c.post("/mcp", json=task_body("tasks/get", tid), headers=hdrs("tasks/get", "f" * 32))
    assert r.status_code == 400 and r.json()["error"]["code"] == mcp_protocol.HEADER_MISMATCH


async def test_tasks_update_rejected_when_not_awaiting_input(setup):
    c, _ = setup(delay=0.2)
    async with c:
        tid = (await _create(c))["taskId"]
        r = await c.post("/mcp", json=task_body("tasks/update", tid, inputResponses={}),
                         headers=hdrs("tasks/update", tid))
    assert r.json()["error"]["code"] == mcp_protocol.INVALID_PARAMS


async def test_removed_tasks_methods_are_method_not_found(setup):
    c, _ = setup()
    async with c:
        for m in ("tasks/result", "tasks/list"):
            body = {"jsonrpc": "2.0", "id": 9, "method": m, "params": {"_meta": _meta(EXT)}}
            r = await c.post("/mcp", json=body, headers=hdrs(m, None))
            assert r.status_code == 404 and r.json()["error"]["code"] == mcp_protocol.METHOD_NOT_FOUND


# ── scope / neutrality ────────────────────────────────────────────────────────

async def test_discover_advertises_tasks_extension(setup):
    c, _ = setup()
    async with c:
        body = {"jsonrpc": "2.0", "id": 1, "method": "server/discover", "params": {"_meta": _meta({})}}
        r = await c.post("/mcp", json=body, headers=hdrs("server/discover", None))
    assert tasks.EXTENSION_ID in r.json()["result"]["capabilities"]["extensions"]


async def test_legacy_call_never_becomes_a_task(setup):
    c, _ = setup(mode="always")
    async with c:
        r = await c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                       "params": {"name": "db_query_simple", "arguments": {}}})
    assert r.status_code == 200 and "taskId" not in r.json()["result"]


async def test_full_store_falls_back_to_synchronous(setup, monkeypatch):
    monkeypatch.setattr(tasks, "MAX_TASKS", 1)
    c, _ = setup(delay=0.2)
    async with c:
        first = await _create(c, rid=1)
        second = await _create(c, rid=2)
    assert first["resultType"] == "task" and second["resultType"] == "complete"


async def test_task_execution_goes_through_wfq_admission(setup):
    """Materializing a task changes delivery, not scheduling: with cap 1 the second task's
    call queues at the gate exactly like a synchronous call would."""
    c, _ = setup(delay=0.2, qos=True)
    async with c:
        await proxy._sched.set_capacity("postgres", 1)
        t1, t2 = (await _create(c, rid=1))["taskId"], (await _create(c, rid=2))["taskId"]
        await asyncio.sleep(0.05)
        gate = proxy._sched.snapshot()["postgres"]
        assert gate["in_flight"] == 1 and gate["waiting"] == 1
        await _wait_status(c, t1, "completed")
        await _wait_status(c, t2, "completed")
    assert proxy._window[-1][4] > 0   # second call recorded a real WFQ queue wait (queue_ms)
