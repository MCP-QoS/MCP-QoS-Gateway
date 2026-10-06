"""
MCP Tasks extension (`io.modelcontextprotocol/tasks`, SEP-2663) — policy-neutral store.

A server that a client has opted in to (per request, via
`_meta.clientCapabilities.extensions["io.modelcontextprotocol/tasks"]`) MAY answer a
`tools/call` with a durable task handle (`resultType: "task"`) instead of the result; the client
then polls `tasks/get`, and may `tasks/cancel`. This module is the gateway's task store.

POLICY-NEUTRAL by design. Whether a call becomes a task is decided by `TASK_MODE`:

    off     (default) never materialize a task — identical to the core protocol, so no
            experiment is affected;
    always  materialize every eligible opted-in tools/call — protocol conformance mode.

There is deliberately NO congestion- or QoS-driven decision here. A task's execution runs the
very same tools/call hot path (classify -> WFQ -> admission -> forward), so materializing a task
changes only how the result is delivered, never how the call is scheduled.

Security model: the spec requires authorization on every task request, but this gateway has no
authenticated caller identity (agent labels are self-reported). Task ids are therefore treated
as BEARER TOKENS — 128 random bits (spec: "sufficient entropy that a third party cannot
enumerate or guess them"); there is no tasks/list. The self-reported owner label is recorded
for logs only. Real per-caller authorization needs authenticated identity upstream.

Single-process store: a task is "durably created" once it is in this process's table (the
spec's condition before returning a handle). A multi-replica gateway would need a shared store
and `Mcp-Name: {taskId}` affinity routing.
"""
from __future__ import annotations

import asyncio
import os
import secrets
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone

EXTENSION_ID = "io.modelcontextprotocol/tasks"

TASK_MODE = os.environ.get("MCPQOS_TASKS", "off").lower()
TTL_MS = int(os.environ.get("MCPQOS_TASK_TTL_MS", "300000"))       # 5 min
POLL_INTERVAL_MS = int(os.environ.get("MCPQOS_TASK_POLL_MS", "1000"))
MAX_TASKS = int(os.environ.get("MCPQOS_MAX_TASKS", "10000"))

TERMINAL = frozenset({"completed", "failed", "cancelled"})


def client_opted_in(client_capabilities: dict) -> bool:
    ext = client_capabilities.get("extensions") if isinstance(client_capabilities, dict) else None
    return isinstance(ext, dict) and EXTENSION_ID in ext


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


@dataclass
class Task:
    task_id: str
    owner: str                       # self-reported label, logging only
    created: float
    updated: float
    ttl_ms: int | None
    poll_interval_ms: int
    status: str = "working"
    status_message: str | None = None
    result: dict | None = None       # CallToolResult when completed
    error: dict | None = None        # JSON-RPC error when failed
    _runner: asyncio.Task | None = field(default=None, repr=False)

    def fields(self) -> dict:
        d = {"taskId": self.task_id, "status": self.status,
             "createdAt": _iso(self.created), "lastUpdatedAt": _iso(self.updated),
             "ttlMs": self.ttl_ms, "pollIntervalMs": self.poll_interval_ms}
        if self.status_message:
            d["statusMessage"] = self.status_message
        return d

    def create_result(self) -> dict:
        """CreateTaskResult (the tools/call answer)."""
        return {"resultType": "task", **self.fields()}

    def get_result(self) -> dict:
        """GetTaskResult (the tasks/get answer); carries the outcome once terminal."""
        out = {"resultType": "complete", **self.fields()}
        if self.status == "completed" and self.result is not None:
            out["result"] = self.result
        elif self.status == "failed" and self.error is not None:
            out["error"] = self.error
        return out

    def expired(self, now: float) -> bool:
        return self.ttl_ms is not None and now > self.created + self.ttl_ms / 1000.0


Runner = Callable[[], Awaitable[tuple[dict, int]]]


class TaskStore:
    def __init__(self) -> None:
        self._tasks: dict[str, Task] = {}

    def __len__(self) -> int:
        return len(self._tasks)

    # ------------------------------------------------------------------ policy
    def should_materialize(self, client_capabilities: dict, mode: str | None = None) -> bool:
        """Neutral policy: only the configured mode and the client's per-request opt-in.
        MUST NOT return a task to a client that did not opt in on this request."""
        mode = TASK_MODE if mode is None else mode
        if mode != "always" or not client_opted_in(client_capabilities):
            return False
        self._purge(time.time())
        return len(self._tasks) < MAX_TASKS   # full store: serve synchronously instead

    # ------------------------------------------------------------------ lifecycle
    def create(self, owner: str, runner: Runner) -> Task:
        """Insert the task (durable from here on), then start executing it."""
        now = time.time()
        task = Task(task_id=secrets.token_hex(16), owner=owner, created=now, updated=now,
                    ttl_ms=TTL_MS, poll_interval_ms=POLL_INTERVAL_MS,
                    status_message="The operation is now in progress.")
        self._tasks[task.task_id] = task
        task._runner = asyncio.get_running_loop().create_task(self._run(task, runner))
        # Also covers a cancel that lands before the coroutine's first step (no except runs).
        task._runner.add_done_callback(
            lambda r: r.cancelled() and self._finish(task, "cancelled", "Cancelled by client."))
        return task

    async def _run(self, task: Task, runner: Runner) -> None:
        try:
            payload, _status = await runner()
        except asyncio.CancelledError:
            self._finish(task, "cancelled", "Cancelled by client.")
            raise
        except Exception as e:  # noqa: BLE001 -- surfaced to the client as a failed task
            self._finish(task, "failed", "Internal error.",
                         error={"code": -32603, "message": f"internal error: {type(e).__name__}"})
            return
        if isinstance(payload, dict) and "error" in payload:
            self._finish(task, "failed", "The operation failed.", error=payload["error"])
        else:
            result = (payload or {}).get("result") if isinstance(payload, dict) else None
            self._finish(task, "completed", "The operation has completed.", result=result or {})

    def _finish(self, task: Task, status: str, message: str, result=None, error=None) -> None:
        if task.status in TERMINAL:
            return
        task.status, task.status_message = status, message
        task.result, task.error = result, error
        task.updated = time.time()

    def get(self, task_id) -> Task | None:
        self._purge(time.time())
        return self._tasks.get(task_id) if isinstance(task_id, str) else None

    def cancel(self, task_id) -> Task | None:
        """Cooperative cancel: signal the runner; the status turns `cancelled` once it stops.
        A call already handed to the backend is abandoned at the proxy (its admission slot is
        released), not recalled from the backend."""
        task = self.get(task_id)
        if task is not None and task.status not in TERMINAL and task._runner is not None:
            task._runner.cancel()
        return task

    def _purge(self, now: float) -> None:
        for tid in [t for t, task in self._tasks.items() if task.expired(now)]:
            task = self._tasks.pop(tid)
            if task._runner is not None and not task._runner.done():
                task._runner.cancel()

    async def aclose(self) -> None:
        runners = [t._runner for t in self._tasks.values() if t._runner and not t._runner.done()]
        for r in runners:
            r.cancel()
        if runners:
            await asyncio.gather(*runners, return_exceptions=True)
