"""
Access control for the management surfaces: the gateway's `/control/*` and `/trust/state`
routes, and the Research Lab server.

Threat model. The management API can reconfigure admission, register upstream MCP servers
and (for stdio upstreams) start programs. Three kinds of caller must not reach it:

  1. A remote host, when the gateway listens on a non-loopback address (Docker, `--host 0.0.0.0`).
  2. A web page open in the operator's browser. A page can send requests to
     http://127.0.0.1:8010 (cross-site request forgery), or rebind its own domain name to
     127.0.0.1 so its requests look same-origin (DNS rebinding).
  3. Anything that reaches the API through another local service that forwards requests.

Policy for every management request (`check`):

  * A browser request from a non-local origin is refused (403): an `Origin` header that is not
    a localhost origin or listed in MCPQOS_ALLOWED_ORIGINS, a literal `Origin: null`, or
    `Sec-Fetch-Site: cross-site`.
  * A valid admin token (MCPQOS_ADMIN_TOKEN, sent as `Authorization: Bearer <token>` or
    `X-MCPQoS-Admin-Token`) is accepted from anywhere. A wrong token is refused (401).
  * Without a token, only requests from a loopback address that name a local `Host` are
    accepted. The `Host` test defeats DNS rebinding: a rebound page still sends its own name.
    This keeps the controllers and experiment harnesses, which call the API over 127.0.0.1,
    working unchanged. Set MCPQOS_ADMIN_LOOPBACK=0 to require the token from local callers
    too, e.g. behind a reverse proxy on the same machine.

Upstream registration is restricted separately, because it reaches other systems:

  * stdio upstreams start a program. They are refused unless the program's name is listed in
    MCPQOS_STDIO_ALLOWLIST (comma-separated, e.g. `npx,uvx`). The list names programs, not
    argument lists: an allowed `npx` can still run any package an admin names.
  * HTTP upstreams must be http(s). Link-local, multicast, reserved and unspecified addresses
    (including cloud metadata services such as 169.254.169.254) are always refused; other
    non-public addresses (RFC 1918, CGNAT) are refused unless MCPQOS_UPSTREAM_ALLOW_PRIVATE=1.
    Loopback is allowed: a local MCP server is the normal development setup. Hosts listed in
    MCPQOS_UPSTREAM_ALLOW_HOSTS skip the address test. The name is resolved at check time, so
    a name that changes its address afterwards is not caught.

None of this authenticates agents on `/mcp`: tier labels there remain self-reported.
"""
from __future__ import annotations

import hmac
import ipaddress
import os
import re
import shlex
import socket
from urllib.parse import urlsplit

_LOCAL_HOST = re.compile(r"^(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$", re.IGNORECASE)
_LOCAL_ORIGIN = re.compile(r"^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$", re.IGNORECASE)
_METADATA_NAMES = {"metadata", "metadata.google.internal", "metadata.goog"}


def _env_set(name: str) -> set[str]:
    return {x.strip() for x in os.environ.get(name, "").split(",") if x.strip()}


def admin_token() -> str:
    return os.environ.get("MCPQOS_ADMIN_TOKEN", "").strip()


def admin_headers() -> dict[str, str]:
    """Headers a local tool should send when it forwards to the gateway's control API."""
    tok = admin_token()
    return {"Authorization": f"Bearer {tok}"} if tok else {}


def _is_loopback(host: str | None) -> bool:
    if not host:
        return False
    try:
        return ipaddress.ip_address(host.split("%")[0]).is_loopback
    except ValueError:
        return False


def browser_refusal(origin: str | None, sec_fetch_site: str | None) -> str | None:
    """Reason to refuse a request sent by a web page from another site, else None."""
    if origin is not None:
        if origin == "null" or not (_LOCAL_ORIGIN.match(origin)
                                    or origin in _env_set("MCPQOS_ALLOWED_ORIGINS")):
            return f"origin {origin!r} is not allowed"
    if (sec_fetch_site or "").lower() == "cross-site":
        return "cross-site browser request"
    return None


def _presented_token(headers) -> str | None:
    auth = headers.get("authorization") or ""
    if auth[:7].lower() == "bearer ":
        return auth[7:].strip()
    return headers.get("x-mcpqos-admin-token")


def check(client_host: str | None, headers) -> tuple[int, str] | None:
    """Decide one management request. Returns None to allow it, else (status, reason).
    `headers` is any case-insensitive mapping (Starlette Headers)."""
    why = browser_refusal(headers.get("origin"), headers.get("sec-fetch-site"))
    if why:
        return 403, why
    token, given = admin_token(), _presented_token(headers)
    if given is not None:
        if token and hmac.compare_digest(given.encode(), token.encode()):
            return None
        return 401, "invalid admin token"
    if (os.environ.get("MCPQOS_ADMIN_LOOPBACK", "1") != "0" and _is_loopback(client_host)
            and _LOCAL_HOST.match(headers.get("host") or "")):
        return None
    if token:
        return 401, "admin token required"
    return 403, ("the control API accepts only requests from this machine; "
                 "set MCPQOS_ADMIN_TOKEN to administer it remotely")


def local_only_refusal(client_host: str | None, headers) -> str | None:
    """Stricter rule for the Research Lab, which can start processes: loopback client, local
    Host, and no browser request from another site. No token path."""
    why = browser_refusal(headers.get("origin"), headers.get("sec-fetch-site"))
    if why:
        return why
    if not _is_loopback(client_host):
        return "the lab accepts only requests from this machine"
    if not _LOCAL_HOST.match(headers.get("host") or ""):
        return "the lab must be addressed as localhost or 127.0.0.1"
    return None


class LocalOnlyMiddleware:
    """ASGI middleware applying `local_only_refusal` to HTTP and WebSocket requests."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        from starlette.datastructures import Headers
        client = scope.get("client") or (None, None)
        why = local_only_refusal(client[0], Headers(scope=scope))
        if why is None:
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            return await send({"type": "websocket.close", "code": 1008})
        from starlette.responses import JSONResponse
        return await JSONResponse({"error": why}, status_code=403)(scope, receive, send)


# ------------------------------------------------------------------ upstream registration
def stdio_command(target: str | list[str]) -> list[str]:
    """Split a stdio launch command and check its program against MCPQOS_STDIO_ALLOWLIST.
    Raises PermissionError when stdio launch is disabled or the program is not listed."""
    cmd = list(target) if isinstance(target, list) else shlex.split(target)
    if not cmd:
        raise ValueError("empty stdio command")
    allow = _env_set("MCPQOS_STDIO_ALLOWLIST")
    if not allow:
        raise PermissionError("stdio upstreams are disabled; list the programs the gateway may "
                              "start in MCPQOS_STDIO_ALLOWLIST (e.g. npx,uvx)")
    if cmd[0] not in allow and os.path.basename(cmd[0]) not in allow:
        raise PermissionError(f"program {cmd[0]!r} is not in MCPQOS_STDIO_ALLOWLIST")
    return cmd


def _address_refusal(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> str | None:
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped is not None:
        ip = mapped
    if ip.is_loopback:
        return None
    if ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
        return f"address {ip} is link-local, multicast or reserved"
    if not ip.is_global and os.environ.get("MCPQOS_UPSTREAM_ALLOW_PRIVATE") != "1":
        return (f"address {ip} is private; set MCPQOS_UPSTREAM_ALLOW_PRIVATE=1 or list the host "
                "in MCPQOS_UPSTREAM_ALLOW_HOSTS")
    return None


def check_http_upstream(url: str) -> None:
    """Refuse upstream URLs that would let the gateway reach internal services (SSRF).
    Blocking: resolves the host name. Raises ValueError or PermissionError."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise ValueError(f"upstream URL must be http or https, not {parts.scheme or 'empty'!r}")
    host = (parts.hostname or "").lower()
    if not host:
        raise ValueError("upstream URL has no host")
    if host in _env_set("MCPQOS_UPSTREAM_ALLOW_HOSTS"):
        return
    if host.rstrip(".") in _METADATA_NAMES:
        raise PermissionError(f"host {host!r} is a cloud metadata service")
    try:
        ips = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            infos = socket.getaddrinfo(host, parts.port or 80, proto=socket.IPPROTO_TCP)
        except socket.gaierror as e:
            raise ValueError(f"cannot resolve {host!r}: {e}") from e
        ips = [ipaddress.ip_address(i[4][0].split("%")[0]) for i in infos]
    for ip in ips:
        why = _address_refusal(ip)
        if why:
            raise PermissionError(f"upstream {host!r} refused: {why}")
