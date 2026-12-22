"""
Lightweight opt-in W3C traceparent helper & OTLP/HTTP JSON span exporter.

Uses `httpx` + Python stdlib only (zero mandatory OpenTelemetry SDK dependency) so the
public gateway wheel stays minimal while supporting correlation with Langfuse and standard
OTel collectors when `MCPQOS_OTLP_ENDPOINT` (or runtime OTLP config) is set.
"""
from __future__ import annotations

import json
import os
import secrets
import threading
from collections import deque

import httpx

from mcpqos.dataplane import admin_guard


def make_traceparent(
    trace_id: str | None = None,
    _parent_span_id: str | None = None,
) -> tuple[str, str, str]:
    """Generate an outgoing W3C `(traceparent, trace_id, span_id)` tuple.
    Preserves incoming `trace_id` when present so upstream spans correlate end-to-end."""
    tid = trace_id if (trace_id and len(trace_id) == 32) else secrets.token_hex(16)
    sid = secrets.token_hex(8)
    return f"00-{tid}-{sid}-01", tid, sid


def _parse_headers(raw: str) -> dict[str, str]:
    out: dict[str, str] = {}
    s = (raw or "").strip()
    if not s:
        return out
    if s.startswith("{"):
        try:
            obj = json.loads(s)
            if isinstance(obj, dict):
                return {str(k).strip(): str(v).strip() for k, v in obj.items() if str(k).strip()}
        except json.JSONDecodeError:
            return out
    for part in s.split(","):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        if k.strip():
            out[k.strip()] = v.strip()
    return out


class OtlpExporter:
    """Bounded async OTLP/HTTP JSON span exporter (`POST {endpoint}/v1/traces`)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._endpoint: str = os.environ.get("MCPQOS_OTLP_ENDPOINT", "").strip().rstrip("/")
        self._headers: dict[str, str] = _parse_headers(os.environ.get("MCPQOS_OTLP_HEADERS", ""))
        self._service_name: str = os.environ.get("MCPQOS_OTLP_SERVICE", "mcp-qos-gateway").strip() or "mcp-qos-gateway"
        self._queue: deque[dict] = deque(maxlen=4096)
        self._exported: int = 0
        self._dropped: int = 0
        self._last_error: str | None = None
        self._client: httpx.AsyncClient | None = None

    def configure(self, *, endpoint: str | None = None, headers: dict[str, str] | None = None,
                  service_name: str | None = None) -> dict:
        if endpoint is not None:
            ep = endpoint.strip().rstrip("/")
            if ep:
                admin_guard.check_http_upstream(ep)
            with self._lock:
                self._endpoint = ep
        with self._lock:
            if headers is not None:
                self._headers = {str(k).strip(): str(v).strip() for k, v in headers.items() if str(k).strip()}
            if service_name is not None and service_name.strip():
                self._service_name = service_name.strip()
        return self.status()

    @property
    def enabled(self) -> bool:
        with self._lock:
            return bool(self._endpoint)

    def status(self) -> dict:
        with self._lock:
            return {
                "enabled": bool(self._endpoint),
                "endpoint": self._endpoint or None,
                "service_name": self._service_name,
                "header_names": sorted(self._headers.keys()),
                "queued": len(self._queue),
                "exported": self._exported,
                "dropped": self._dropped,
                "last_error": self._last_error,
            }

    def record_call_span(self, call: dict, *, start_ns: int, end_ns: int) -> None:
        if not self.enabled:
            return
        trace_id = (call.get("trace_id") or secrets.token_hex(16))
        span_id = (call.get("span_id") or secrets.token_hex(8))
        parent_span_id = call.get("parent_span_id")
        attrs = [
            ("mcp.tool.name", str(call.get("tool") or "")),
            ("mcp.qos.tier", str(call.get("tier") or "")),
            ("mcp.qos.backend_id", str(call.get("backend") or "")),
            ("mcp.upstream.name", str(call.get("upstream") or "legacy")),
            ("mcp.agent.name", str(call.get("agent") or "unknown")),
            ("mcp.agent.verified", bool(call.get("identity_verified"))),
            ("mcp.qos.queue_ms", float(call.get("queue_ms") or 0.0)),
            ("mcp.qos.exec_ms", float(call.get("exec_ms") or 0.0)),
            ("mcp.qos.total_ms", float(call.get("total_ms") or 0.0)),
            ("mcp.protocol.era", str(call.get("protocol_era") or "legacy")),
            ("mcp.policy.source", str(call.get("policy_source") or "auto")),
        ]
        otlp_attrs = []
        for k, v in attrs:
            if isinstance(v, bool):
                otlp_attrs.append({"key": k, "value": {"boolValue": v}})
            elif isinstance(v, float):
                otlp_attrs.append({"key": k, "value": {"doubleValue": v}})
            else:
                otlp_attrs.append({"key": k, "value": {"stringValue": v}})
        span = {
            "traceId": trace_id,
            "spanId": span_id,
            "name": f"mcp.tools/call {call.get('tool') or 'unknown'}",
            "kind": 2,  # SERVER
            "startTimeUnixNano": str(max(0, start_ns)),
            "endTimeUnixNano": str(max(start_ns, end_ns)),
            "attributes": otlp_attrs,
            "status": {"code": 1 if call.get("ok") else 2, "message": call.get("error") or ""},
        }
        if parent_span_id:
            span["parentSpanId"] = parent_span_id
        with self._lock:
            if len(self._queue) >= 4096:
                self._dropped += 1
            self._queue.append(span)

    def build_payload(self, spans: list[dict]) -> dict:
        with self._lock:
            service_name = self._service_name
        return {
            "resourceSpans": [{
                "resource": {
                    "attributes": [{"key": "service.name", "value": {"stringValue": service_name}}],
                },
                "scopeSpans": [{
                    "scope": {"name": "mcpqos.gateway"},
                    "spans": spans,
                }],
            }],
        }

    async def flush_once(self) -> int:
        with self._lock:
            ep = self._endpoint
            hdrs = dict(self._headers)
            if not ep or not self._queue:
                return 0
            batch: list[dict] = []
            while self._queue and len(batch) < 100:
                batch.append(self._queue.popleft())
        target = ep if ep.endswith("/v1/traces") else f"{ep}/v1/traces"
        try:
            if self._client is None:
                self._client = httpx.AsyncClient(timeout=httpx.Timeout(10.0), follow_redirects=False)
            resp = await self._client.post(
                target,
                json=self.build_payload(batch),
                headers={**hdrs, "content-type": "application/json"},
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"OTLP collector returned HTTP {resp.status_code}")
            with self._lock:
                self._exported += len(batch)
                self._last_error = None
            return len(batch)
        except Exception as e:  # noqa: BLE001
            with self._lock:
                self._last_error = f"{type(e).__name__}: {e}"
                self._dropped += len(batch)
            return 0

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None
