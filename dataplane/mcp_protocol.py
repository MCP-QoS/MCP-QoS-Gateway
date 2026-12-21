"""
MCP wire protocol, 2026-07-28 revision ("modern") — request context + validation.

The 2026-07-28 revision makes MCP stateless: no `initialize` handshake, no `Mcp-Session-Id`.
Every request carries its protocol version and client capabilities in `params._meta`, and on
Streamable HTTP mirrors `method` / `params.name|uri` into `Mcp-Method` / `Mcp-Name` headers so
gateways can route and meter without parsing the body. This module turns one HTTP request
into a normalized `MCPRequestContext`, enforcing the transport's server-validation rules
(header/body agreement, required `_meta` fields, supported versions).

The proxy is DUAL-ERA. A request is served on the modern path when it declares a protocol
version in `_meta` or a modern `MCP-Protocol-Version` header; everything else — `initialize`
and the header-less `tools/call` the load generators send — stays on the legacy path,
byte-for-byte as before, so historical experiments keep running unchanged.

Identity: `_meta["io.modelcontextprotocol/clientInfo"]` is SELF-REPORTED ("intended for
display, logging, and debugging" — spec). It is surfaced as `reported_client_name`, never as
an authenticated agent id; nothing here makes agent identity trustworthy.

Trace context: `traceparent` (W3C) is recorded as observability identity (trace id + the
caller's span id) and forwarded unchanged. A trace is not an agent task; task grouping is a
later, separate layer.
"""
from __future__ import annotations

import base64
import binascii
import re
from dataclasses import dataclass, field

MODERN_VERSIONS: tuple[str, ...] = ("2026-07-28",)
# Served only through the legacy `initialize` path (dual-era).
LEGACY_VERSIONS: tuple[str, ...] = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")

META_PROTOCOL_VERSION = "io.modelcontextprotocol/protocolVersion"
META_CLIENT_INFO = "io.modelcontextprotocol/clientInfo"
META_CLIENT_CAPS = "io.modelcontextprotocol/clientCapabilities"
META_SERVER_INFO = "io.modelcontextprotocol/serverInfo"

# JSON-RPC / MCP error codes used on the modern path.
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
HEADER_MISMATCH = -32020
MISSING_REQUIRED_CLIENT_CAPABILITY = -32021
UNSUPPORTED_PROTOCOL_VERSION = -32022

# Methods whose target is mirrored into `Mcp-Name`, and the body field it mirrors. The Tasks
# extension (SEP-2663) mirrors `params.taskId` so intermediaries can route by task.
NAME_FIELD = {"tools/call": "name", "prompts/get": "name", "resources/read": "uri",
              "tasks/get": "taskId", "tasks/update": "taskId", "tasks/cancel": "taskId"}

_SENTINEL = re.compile(r"^=\?base64\?(.*)\?=$", re.DOTALL)
_TRACEPARENT = re.compile(r"^([0-9a-f]{2})-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})$")


class ProtocolError(Exception):
    """A request the modern path must reject. Carries the HTTP status + JSON-RPC error."""

    def __init__(self, http_status: int, code: int, message: str, data: dict | None = None):
        super().__init__(message)
        self.http_status, self.code, self.message, self.data = http_status, code, message, data


@dataclass(frozen=True)
class MCPRequestContext:
    era: str                                  # "modern" | "legacy"
    method: str | None
    request_id: str | int | None
    protocol_version: str | None = None       # modern: validated header == _meta value
    name: str | None = None                   # tool / prompt name or resource uri
    reported_client_name: str | None = None   # self-reported clientInfo.name — NOT authenticated
    reported_client_version: str | None = None
    client_capabilities: dict = field(default_factory=dict)
    traceparent: str | None = None            # forwarded unchanged when valid
    trace_id: str | None = None
    parent_span_id: str | None = None         # the caller's span (traceparent parent-id)

    @property
    def modern(self) -> bool:
        return self.era == "modern"


def _meta_of(body) -> dict:
    if not isinstance(body, dict):
        return {}
    params = body.get("params")
    meta = params.get("_meta") if isinstance(params, dict) else None
    return meta if isinstance(meta, dict) else {}


def is_modern(headers: dict, body) -> bool:
    """Era selection per request. `initialize` always selects legacy semantics (spec: an
    `initialize` request selects legacy behavior on a dual-era server)."""
    if isinstance(body, dict) and body.get("method") == "initialize":
        return False
    if META_PROTOCOL_VERSION in _meta_of(body):
        return True
    hv = headers.get("mcp-protocol-version")
    return hv is not None and hv not in LEGACY_VERSIONS


def parse_traceparent(value) -> tuple[str, str] | None:
    """(trace_id, parent_span_id) from a W3C traceparent, or None if absent/invalid. Invalid
    values are ignored, not rejected (W3C: treat as if absent)."""
    if not isinstance(value, str):
        return None
    m = _TRACEPARENT.match(value.strip())
    if not m or m.group(1) == "ff":
        return None
    trace_id, span_id = m.group(2), m.group(3)
    if trace_id == "0" * 32 or span_id == "0" * 16:
        return None
    return trace_id, span_id


def _header_safe(value: str) -> bool:
    """RFC 9110 field value: visible ASCII, space, tab only (headers arrive latin-1 decoded,
    so any non-ASCII byte shows up as a char > 0x7E and fails here)."""
    return all(c in " \t" or 0x21 <= ord(c) <= 0x7E for c in value)


def decode_header_value(value: str) -> str:
    """Undo the `=?base64?...?=` sentinel encoding used for `Mcp-Name` / `Mcp-Param-*`."""
    if not _header_safe(value):
        raise ProtocolError(400, HEADER_MISMATCH, "Header mismatch: header contains invalid characters")
    m = _SENTINEL.match(value)
    if not m:
        return value
    try:
        return base64.b64decode(m.group(1), validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError):
        raise ProtocolError(400, HEADER_MISMATCH, "Header mismatch: malformed base64 header value")


def legacy_context(body) -> MCPRequestContext:
    method = body.get("method") if isinstance(body, dict) else None
    req_id = body.get("id") if isinstance(body, dict) else None
    return MCPRequestContext(era="legacy", method=method, request_id=req_id)


def build_modern_context(headers: dict, body) -> MCPRequestContext:
    """Validate a modern request and return its context. Raises ProtocolError (HTTP 400 +
    JSON-RPC error) per the Streamable HTTP server-validation rules. `headers` must have
    lower-cased keys."""
    if not isinstance(body, dict):
        raise ProtocolError(400, INVALID_REQUEST, "Invalid request: body must be a single JSON-RPC request")
    method = body.get("method")
    if not isinstance(method, str):
        raise ProtocolError(400, INVALID_REQUEST, "Invalid request: missing method")
    params = body.get("params") if isinstance(body.get("params"), dict) else {}
    meta = _meta_of(body)

    # 1. Protocol version: header required, must equal _meta, must be one we serve statelessly.
    hv = headers.get("mcp-protocol-version")
    mv = meta.get(META_PROTOCOL_VERSION)
    if hv is None:
        raise ProtocolError(400, HEADER_MISMATCH, "Header mismatch: missing MCP-Protocol-Version header")
    if mv is None:
        raise ProtocolError(400, INVALID_PARAMS, f"Invalid params: missing _meta['{META_PROTOCOL_VERSION}']")
    if hv != mv:
        raise ProtocolError(400, HEADER_MISMATCH,
                            f"Header mismatch: MCP-Protocol-Version header value '{hv}' "
                            f"does not match body value '{mv}'")
    if mv not in MODERN_VERSIONS:
        raise ProtocolError(400, UNSUPPORTED_PROTOCOL_VERSION, "Unsupported protocol version",
                            {"supported": list(MODERN_VERSIONS + LEGACY_VERSIONS), "requested": mv})

    # 2. Required / typed _meta fields. clientInfo is optional and self-reported.
    caps = meta.get(META_CLIENT_CAPS)
    if not isinstance(caps, dict):
        raise ProtocolError(400, INVALID_PARAMS, f"Invalid params: missing or non-object _meta['{META_CLIENT_CAPS}']")
    info = meta.get(META_CLIENT_INFO)
    if info is not None and not (isinstance(info, dict)
                                 and isinstance(info.get("name"), str)
                                 and isinstance(info.get("version", ""), str)):
        raise ProtocolError(400, INVALID_PARAMS, f"Invalid params: malformed _meta['{META_CLIENT_INFO}']")

    # 3. Mirrored headers must agree with the body.
    hm = headers.get("mcp-method")
    if hm is None:
        raise ProtocolError(400, HEADER_MISMATCH, "Header mismatch: missing Mcp-Method header")
    if not _header_safe(hm):
        raise ProtocolError(400, HEADER_MISMATCH, "Header mismatch: header contains invalid characters")
    if hm != method:
        raise ProtocolError(400, HEADER_MISMATCH,
                            f"Header mismatch: Mcp-Method header value '{hm}' does not match body value '{method}'")
    name = None
    if method in NAME_FIELD:
        body_name = params.get(NAME_FIELD[method])
        raw = headers.get("mcp-name")
        if raw is None:
            raise ProtocolError(400, HEADER_MISMATCH, "Header mismatch: missing Mcp-Name header")
        hn = decode_header_value(raw)
        if hn != body_name:
            raise ProtocolError(400, HEADER_MISMATCH,
                                f"Header mismatch: Mcp-Name header value '{hn}' does not match body value '{body_name}'")
        name = body_name

    tp = meta.get("traceparent")
    parsed = parse_traceparent(tp)
    return MCPRequestContext(
        era="modern", method=method, request_id=body.get("id"), protocol_version=mv, name=name,
        reported_client_name=info.get("name") if info else None,
        reported_client_version=info.get("version") if info else None,
        client_capabilities=caps,
        traceparent=tp if parsed else None,
        trace_id=parsed[0] if parsed else None,
        parent_span_id=parsed[1] if parsed else None,
    )


def origin_allowed(origin: str | None, allowed: set[str]) -> bool:
    """DNS-rebinding guard (spec: servers MUST validate Origin; invalid -> 403). No Origin
    (non-browser clients: agents, load generators) is allowed; localhost origins are allowed;
    anything else must be listed explicitly."""
    if not origin:
        return True
    if origin in allowed:
        return True
    return bool(re.match(r"^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$", origin))
