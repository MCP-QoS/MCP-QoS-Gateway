"""
Stage 3 security hardening helpers for the MCP-QoS gateway (opt-in by default):

  * S1 — Authenticated agent identity (`MCPQOS_AGENT_TOKENS`, `MCPQOS_AGENT_SIGNING_KEY`):
    Verifies `X-Agent-Token` (or `Authorization: Bearer` when no `/mcp` token is configured) and
    returns the authenticated agent name, refusing missing/invalid tokens (401) or mismatched
    self-reported `X-Agent-Name` / `clientInfo.name` claims (403).
  * S2 — Optional `/mcp` bearer token (`MCPQOS_MCP_TOKEN`):
    Requires `Authorization: Bearer <token>` or `X-MCPQoS-Token: <token>` on `POST /mcp`.
  * S5 — Upstream DNS re-check & response-size cap (`MCPQOS_UPSTREAM_DNS_RECHECK`,
    `MCPQOS_MAX_RESPONSE_BYTES`):
    Re-validates upstream HTTP URLs before connecting/forwarding to close the DNS-rebinding
    window, and bounds upstream HTTP/stdio reply sizes.
  * Separate management listener (`MCPQOS_ADMIN_PORT`):
    When set (> 0), serves `/control/*`, `/trust/state`, and `/ui/*` only on a loopback-only
    listener on that port and hides them from the public gateway port.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import os

from mcpqos.dataplane import admin_guard

DEFAULT_MAX_RESPONSE_BYTES = 10 * 1024 * 1024  # 10 MiB


class ResponseTooLargeError(ValueError):
    """Raised when an upstream reply exceeds MCPQOS_MAX_RESPONSE_BYTES."""


def mcp_token() -> str:
    return os.environ.get("MCPQOS_MCP_TOKEN", "").strip()


def agent_signing_key() -> str:
    return os.environ.get("MCPQOS_AGENT_SIGNING_KEY", "").strip()


def agent_tokens() -> dict[str, str]:
    """Parse MCPQOS_AGENT_TOKENS as JSON object or `agent=token,agent2=token2`."""
    raw = os.environ.get("MCPQOS_AGENT_TOKENS", "").strip()
    if not raw:
        return {}
    if raw.startswith("{"):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return {}
        if isinstance(data, dict):
            return {str(k).strip(): str(v).strip()
                    for k, v in data.items() if str(k).strip() and str(v).strip()}
        return {}
    out: dict[str, str] = {}
    for item in raw.split(","):
        if "=" not in item:
            continue
        k, v = item.split("=", 1)
        k, v = k.strip(), v.strip()
        if k and v:
            out[k] = v
    return out


def agent_auth_enabled() -> bool:
    return bool(agent_tokens() or agent_signing_key())


def admin_port() -> int:
    raw = os.environ.get("MCPQOS_ADMIN_PORT", "").strip()
    if not raw:
        return 0
    try:
        port = int(raw)
    except ValueError:
        return 0
    return port if 0 < port <= 65535 else 0


def dns_recheck_enabled() -> bool:
    return os.environ.get("MCPQOS_UPSTREAM_DNS_RECHECK", "1") != "0"


def max_response_bytes() -> int:
    raw = os.environ.get("MCPQOS_MAX_RESPONSE_BYTES", "").strip()
    if not raw:
        return DEFAULT_MAX_RESPONSE_BYTES
    try:
        return max(0, int(raw))
    except ValueError:
        return DEFAULT_MAX_RESPONSE_BYTES


def _bearer(headers) -> str | None:
    auth = headers.get("authorization") or headers.get("Authorization") or ""
    if auth[:7].lower() == "bearer ":
        return auth[7:].strip()
    return None


def check_mcp_auth(headers) -> tuple[int, str] | None:
    """Verify optional `/mcp` bearer token (S2). Returns None if allowed, else (status, reason)."""
    expected = mcp_token()
    if not expected:
        return None
    given = _bearer(headers) or (
        headers.get("x-mcpqos-token") or headers.get("X-MCPQoS-Token") or "").strip() or None
    if not given:
        return 401, "MCP authentication required"
    if not hmac.compare_digest(given.encode(), expected.encode()):
        return 401, "invalid MCP token"
    return None


def mint_agent_token(agent: str, key: str | None = None) -> str:
    """Mint an HMAC-SHA256 signed per-agent token: `v1.<b64url(agent)>.<sig_hex>`."""
    k = (key if key is not None else agent_signing_key()).strip()
    if not k:
        raise ValueError("MCPQOS_AGENT_SIGNING_KEY is required to mint agent tokens")
    if not agent or not agent.strip():
        raise ValueError("agent name is required")
    payload = base64.urlsafe_b64encode(agent.strip().encode("utf-8")).decode("ascii").rstrip("=")
    sig = hmac.new(k.encode("utf-8"), f"v1.{payload}".encode("ascii"), hashlib.sha256).hexdigest()
    return f"v1.{payload}.{sig}"


def verify_agent_token(token: str, registry=None) -> str | None:
    """Validate a per-agent token against static tokens, HMAC signing key, or AgentRegistry."""
    if not token:
        return None
    if registry is not None:
        matched_reg = registry.verify_token(token)
        if matched_reg is not None:
            return matched_reg
    matched: str | None = None
    for name, expected in agent_tokens().items():
        if hmac.compare_digest(token.encode("utf-8"), expected.encode("utf-8")):
            matched = name
    if matched is not None:
        return matched
    key = agent_signing_key()
    if key and token.startswith("v1."):
        parts = token.split(".", 2)
        if len(parts) == 3:
            _, payload, sig = parts
            expected_sig = hmac.new(
                key.encode("utf-8"), f"v1.{payload}".encode("ascii"), hashlib.sha256
            ).hexdigest()
            if hmac.compare_digest(sig.encode("ascii"), expected_sig.encode("ascii")):
                pad = "=" * (-len(payload) % 4)
                try:
                    return base64.urlsafe_b64decode(payload + pad).decode("utf-8")
                except Exception:  # noqa: BLE001
                    return None
    return None


def authenticate_agent(
    headers,
    claimed_name: str | None = None,
    registry=None,
) -> tuple[str | None, tuple[int, str] | None]:
    """Authenticate the caller on `/mcp` when agent auth is required, a token is sent, or the
    caller claims a registered verified agent identity.

    Returns (authenticated_agent, None) when verified, (None, None) for unverified open
    callers when strict auth is disabled, or (None, (http_status, reason)) on failure.
    """
    tok = (headers.get("x-agent-token") or headers.get("X-Agent-Token") or "").strip()
    strict = agent_auth_enabled() or bool(registry is not None and registry.require_auth)
    claimed = (claimed_name or "").strip()
    if not tok and not mcp_token():
        bearer = (_bearer(headers) or "").strip()
        # `Authorization: Bearer` stands in for X-Agent-Token only when agent auth is on, or
        # when it really is an agent token. Otherwise it belongs to something else (a client
        # that always sends one) and must not turn an open gateway's reply into a 401.
        if bearer and (strict or verify_agent_token(bearer, registry=registry)):
            tok = bearer

    if not tok:
        if strict:
            return None, (401, "agent authentication required (send X-Agent-Token)")
        if registry is not None and claimed and registry.has_active_tokens(claimed):
            return None, (401, f"agent {claimed!r} requires authentication (send X-Agent-Token)")
        return None, None

    agent = verify_agent_token(tok, registry=registry)
    if not agent:
        return None, (401, "invalid agent token")
    if claimed and claimed != "unknown" and claimed != agent:
        return None, (403, f"agent identity mismatch: token is for {agent!r}, not {claimed!r}")
    return agent, None


async def recheck_upstream_url(url: str) -> None:
    """Re-run SSRF/DNS validation before connecting or forwarding to an HTTP upstream."""
    if not dns_recheck_enabled():
        return
    await asyncio.to_thread(admin_guard.check_http_upstream, url)


def check_http_response_size(resp, limit: int | None = None) -> None:
    """Enforce MCPQOS_MAX_RESPONSE_BYTES on an HTTP upstream response."""
    cap = max_response_bytes() if limit is None else limit
    if cap <= 0:
        return
    headers = getattr(resp, "headers", None) or {}
    raw_len = headers.get("content-length") if hasattr(headers, "get") else None
    if raw_len is not None:
        try:
            cl = int(raw_len)
        except (TypeError, ValueError):
            cl = None
        if cl is not None and cl > cap:
            raise ResponseTooLargeError(
                f"upstream response Content-Length {raw_len} exceeds limit {cap}")
    content = getattr(resp, "content", None)
    if isinstance(content, (bytes, bytearray)) and len(content) > cap:
        raise ResponseTooLargeError(f"upstream response size {len(content)} exceeds limit {cap}")
    text = getattr(resp, "text", None)
    if isinstance(text, str) and not isinstance(content, (bytes, bytearray)):
        size = len(text.encode("utf-8", errors="ignore"))
        if size > cap:
            raise ResponseTooLargeError(f"upstream response size {size} exceeds limit {cap}")
