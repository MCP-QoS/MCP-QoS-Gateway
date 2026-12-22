"""
Gateway -> Upstream MCP Server authentication & credential store.

Keeps upstream server credentials strictly separate from both:
  1. Client -> Gateway tokens (`security.py`, `agent_registry.py`), and
  2. Non-secret reconnect recipes in `~/.mcpqos/gateway.json`.

Supports:
  - `none`
  - `bearer` (literal secret or `env:VAR_NAME` reference)
  - `headers` (custom headers map; values may use `env:VAR_NAME`)
  - `oauth2` (RFC 9728 Protected Resource Metadata + RFC 8414 Auth Server Metadata,
    OAuth 2.0 Authorization Code + PKCE S256, optional Dynamic Client Registration,
    Client Credentials grant, and automatic refresh-token rotation)

Secrets are persisted locally in `~/.mcpqos/credentials.json` (`MCPQOS_CREDENTIALS_PATH`)
with `0o600` file permissions and are NEVER returned by `/control/upstreams` or logged.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import secrets
import threading
import time
from urllib.parse import urlencode, urljoin, urlparse

import httpx

from mcpqos.dataplane import admin_guard, security

CREDENTIALS_PATH = os.environ.get(
    "MCPQOS_CREDENTIALS_PATH",
    os.path.join(os.path.expanduser("~"), ".mcpqos", "credentials.json"),
)

VALID_AUTH_TYPES = {"none", "bearer", "headers", "oauth2"}
_DISALLOWED_HEADERS = {"host", "content-length", "transfer-encoding", "connection"}


def _resolve_secret_value(raw: str | None) -> tuple[str | None, str | None]:
    """Return `(resolved_value, missing_env_var)` handling `env:VAR_NAME` references."""
    if not raw:
        return None, None
    s = str(raw).strip()
    if s.startswith("env:"):
        var = s[4:].strip()
        if not var:
            return None, "<empty>"
        val = os.environ.get(var)
        return (val, None) if val else (None, var)
    return s, None


def _env_ref_name(raw: str | None) -> str | None:
    if not raw:
        return None
    s = str(raw).strip()
    if s.startswith("env:"):
        return s[4:].strip() or None
    return None


def _origin_root(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}"


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


class CredentialStore:
    """Thread-safe upstream credential store with redacted summaries and OAuth2 helpers."""

    def __init__(self, path: str | None = None):
        self._path = path or os.environ.get("MCPQOS_CREDENTIALS_PATH", CREDENTIALS_PATH)
        self._lock = threading.Lock()
        self._entries: dict[str, dict] = {}
        self._pending_oauth: dict[str, dict] = {}  # state -> pending PKCE transaction

    def load(self) -> None:
        try:
            with open(self._path, encoding="utf-8") as fh:
                data = json.load(fh) or {}
        except (OSError, json.JSONDecodeError):
            return
        entries = data.get("credentials") or {}
        if isinstance(entries, dict):
            with self._lock:
                self._entries = {
                    str(k): dict(v) for k, v in entries.items()
                    if isinstance(v, dict) and str(k).strip()
                }

    def _save_locked(self) -> None:
        payload = {"credentials": self._entries, "updated": round(time.time(), 3)}
        try:
            parent = os.path.dirname(self._path) or "."
            os.makedirs(parent, exist_ok=True)
            tmp = self._path + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
            os.replace(tmp, self._path)
            try:
                os.chmod(self._path, 0o600)
            except OSError:
                pass
        except OSError:
            pass

    @staticmethod
    def key_for(upstream_name: str | None, target: str | None = None) -> str:
        k = (upstream_name or target or "").strip()
        if not k:
            raise ValueError("upstream key or target is required")
        return k

    def configure(self, key: str, cfg: dict | None) -> dict:
        """Set or update authentication configuration for an upstream."""
        key = key.strip()
        if not key:
            raise ValueError("upstream key is required")
        if not cfg or (cfg.get("auth_type") or "none").strip().lower() == "none":
            with self._lock:
                self._entries.pop(key, None)
                self._save_locked()
            return self.public_summary(key)

        auth_type = (cfg.get("auth_type") or "").strip().lower()
        if auth_type not in VALID_AUTH_TYPES:
            raise ValueError(f"unsupported auth_type {auth_type!r}")

        with self._lock:
            existing = dict(self._entries.get(key) or {})
            record: dict = {"auth_type": auth_type, "updated": round(time.time(), 3)}

            if auth_type == "bearer":
                token = (cfg.get("token") or "").strip()
                if not token and existing.get("auth_type") == "bearer":
                    token = existing.get("token") or ""
                if not token:
                    raise ValueError("bearer auth requires token or env:VAR_NAME")
                record["token"] = token

            elif auth_type == "headers":
                raw_hdrs = cfg.get("headers") or {}
                if not isinstance(raw_hdrs, dict) or not raw_hdrs:
                    if existing.get("auth_type") == "headers" and existing.get("headers"):
                        cleaned_hdrs = dict(existing["headers"])
                    else:
                        raise ValueError("headers auth requires a non-empty header mapping")
                else:
                    cleaned_hdrs = {}
                    for hk, hv in raw_hdrs.items():
                        k_str = str(hk).strip()
                        v_str = str(hv).strip()
                        if not k_str or not v_str:
                            continue
                        if k_str.lower() in _DISALLOWED_HEADERS:
                            raise ValueError(f"header {k_str!r} cannot be overridden")
                        cleaned_hdrs[k_str] = v_str
                    if not cleaned_hdrs:
                        raise ValueError("headers auth requires at least one non-empty header")
                record["headers"] = cleaned_hdrs

            elif auth_type == "oauth2":
                prev_oauth = existing if existing.get("auth_type") == "oauth2" else {}
                grant = (cfg.get("grant_type") or prev_oauth.get("grant_type") or "authorization_code").strip().lower()
                if grant not in ("authorization_code", "client_credentials"):
                    raise ValueError(f"unsupported OAuth grant_type {grant!r}")
                scopes_raw = cfg.get("scopes")
                if isinstance(scopes_raw, str):
                    scopes = [s for s in scopes_raw.replace(",", " ").split() if s]
                elif isinstance(scopes_raw, list):
                    scopes = [str(s).strip() for s in scopes_raw if str(s).strip()]
                else:
                    scopes = list(prev_oauth.get("scopes") or [])
                record.update({
                    "grant_type": grant,
                    "client_id": (cfg.get("client_id") if cfg.get("client_id") is not None else prev_oauth.get("client_id") or "").strip(),
                    "client_secret": (cfg.get("client_secret") if cfg.get("client_secret") not in (None, "") else prev_oauth.get("client_secret") or "").strip(),
                    "scopes": scopes,
                    "authorization_endpoint": (cfg.get("authorization_endpoint") if cfg.get("authorization_endpoint") is not None else prev_oauth.get("authorization_endpoint") or "").strip(),
                    "token_endpoint": (cfg.get("token_endpoint") if cfg.get("token_endpoint") is not None else prev_oauth.get("token_endpoint") or "").strip(),
                    "registration_endpoint": (cfg.get("registration_endpoint") if cfg.get("registration_endpoint") is not None else prev_oauth.get("registration_endpoint") or "").strip(),
                    "access_token": prev_oauth.get("access_token") or "",
                    "refresh_token": prev_oauth.get("refresh_token") or "",
                    "token_type": prev_oauth.get("token_type") or "Bearer",
                    "expires_at": float(prev_oauth.get("expires_at") or 0.0),
                })

            self._entries[key] = record
            self._save_locked()
        return self.public_summary(key)

    def delete(self, key: str) -> bool:
        with self._lock:
            removed = self._entries.pop(key.strip(), None) is not None
            if removed:
                self._save_locked()
            return removed

    def public_summary(self, key: str | None) -> dict:
        if not key:
            return {"auth_type": "none", "configured": False, "status": "none", "has_secret": False}
        with self._lock:
            rec = dict(self._entries.get(key.strip()) or {})
        if not rec:
            return {"auth_type": "none", "configured": False, "status": "none", "has_secret": False}

        atype = rec.get("auth_type", "none")
        if atype == "bearer":
            tok = rec.get("token", "")
            ref = _env_ref_name(tok)
            resolved, missing = _resolve_secret_value(tok)
            return {
                "auth_type": "bearer",
                "configured": True,
                "status": "missing_env" if missing else ("ready" if resolved else "empty"),
                "has_secret": bool(resolved or ref),
                "env_refs": [ref] if ref else [],
                "missing_env": [missing] if missing else [],
            }
        if atype == "headers":
            hdrs = rec.get("headers") or {}
            env_refs = []
            missing = []
            for v in hdrs.values():
                ref = _env_ref_name(v)
                if ref:
                    env_refs.append(ref)
                _, miss = _resolve_secret_value(v)
                if miss:
                    missing.append(miss)
            return {
                "auth_type": "headers",
                "configured": True,
                "status": "missing_env" if missing else "ready",
                "has_secret": bool(hdrs),
                "header_names": sorted(hdrs.keys()),
                "env_refs": sorted(set(env_refs)),
                "missing_env": sorted(set(missing)),
            }
        if atype == "oauth2":
            now = time.time()
            has_acc = bool(rec.get("access_token"))
            exp = float(rec.get("expires_at") or 0.0)
            expired = has_acc and exp > 0 and exp <= now
            if rec.get("grant_type") == "client_credentials":
                status = "ready" if (has_acc and not expired) or (rec.get("client_id") and rec.get("token_endpoint")) else "needs_config"
            else:
                status = "ready" if (has_acc and not expired) else ("expired" if has_acc else "pending_oauth")
            cs_ref = _env_ref_name(rec.get("client_secret"))
            return {
                "auth_type": "oauth2",
                "configured": True,
                "status": status,
                "has_secret": bool(rec.get("access_token") or rec.get("client_secret") or rec.get("refresh_token")),
                "env_refs": [cs_ref] if cs_ref else [],
                "oauth": {
                    "grant_type": rec.get("grant_type", "authorization_code"),
                    "client_id": rec.get("client_id") or None,
                    "scopes": rec.get("scopes") or [],
                    "expires_at": exp or None,
                    "has_refresh_token": bool(rec.get("refresh_token")),
                    "authorization_endpoint": rec.get("authorization_endpoint") or None,
                    "token_endpoint": rec.get("token_endpoint") or None,
                },
            }
        return {"auth_type": "none", "configured": False, "status": "none", "has_secret": False}

    # ------------------------------------------------------------------ OAuth2 discovery & flows
    async def discover_oauth(self, target_url: str, client: httpx.AsyncClient) -> dict:
        """Discover OAuth 2.0 metadata via RFC 9728 / RFC 8414 (with SSRF checks)."""
        await security.recheck_upstream_url(target_url)
        root = _origin_root(target_url)
        auth_server = root
        scopes: list[str] = []

        # 1. RFC 9728 Protected Resource Metadata
        for prm_url in (
            urljoin(root + "/", ".well-known/oauth-protected-resource" + (urlparse(target_url).path or "")),
            urljoin(root + "/", ".well-known/oauth-protected-resource"),
        ):
            try:
                await security.recheck_upstream_url(prm_url)
                resp = await client.get(prm_url, timeout=10.0)
                if resp.status_code == 200:
                    data = resp.json()
                    servers = data.get("authorization_servers") or []
                    if servers and isinstance(servers[0], str):
                        auth_server = servers[0].rstrip("/")
                    if isinstance(data.get("scopes_supported"), list):
                        scopes = [str(s) for s in data["scopes_supported"] if s]
                    break
            except Exception:
                continue

        # 2. RFC 8414 Authorization Server Metadata (or OIDC discovery fallback)
        meta: dict = {}
        for md_url in (
            f"{auth_server}/.well-known/oauth-authorization-server",
            f"{auth_server}/.well-known/openid-configuration",
        ):
            try:
                await security.recheck_upstream_url(md_url)
                resp = await client.get(md_url, timeout=10.0)
                if resp.status_code == 200:
                    meta = resp.json()
                    if isinstance(meta, dict) and meta.get("token_endpoint"):
                        break
            except Exception:
                continue

        return {
            "authorization_endpoint": meta.get("authorization_endpoint") or f"{auth_server}/authorize",
            "token_endpoint": meta.get("token_endpoint") or f"{auth_server}/token",
            "registration_endpoint": meta.get("registration_endpoint") or "",
            "scopes_supported": meta.get("scopes_supported") or scopes,
        }

    async def start_oauth_pkce(
        self,
        key: str,
        target_url: str,
        redirect_uri: str,
        client: httpx.AsyncClient,
    ) -> dict:
        """Prepare an OAuth 2.0 Authorization Code + PKCE redirect URL."""
        with self._lock:
            rec = dict(self._entries.get(key) or {})
        if rec.get("auth_type") != "oauth2":
            rec = {"auth_type": "oauth2", "grant_type": "authorization_code", "scopes": []}

        auth_ep = rec.get("authorization_endpoint") or ""
        tok_ep = rec.get("token_endpoint") or ""
        reg_ep = rec.get("registration_endpoint") or ""
        if not auth_ep or not tok_ep:
            disc = await self.discover_oauth(target_url, client)
            auth_ep = auth_ep or disc["authorization_endpoint"]
            tok_ep = tok_ep or disc["token_endpoint"]
            reg_ep = reg_ep or disc.get("registration_endpoint", "")
            if not rec.get("scopes") and disc.get("scopes_supported"):
                rec["scopes"] = list(disc["scopes_supported"])

        await asyncio.to_thread(admin_guard.check_http_upstream, auth_ep)
        await asyncio.to_thread(admin_guard.check_http_upstream, tok_ep)

        client_id = (rec.get("client_id") or "").strip()
        client_secret = (rec.get("client_secret") or "").strip()
        if not client_id and reg_ep:
            await asyncio.to_thread(admin_guard.check_http_upstream, reg_ep)
            reg_resp = await client.post(reg_ep, json={
                "client_name": "MCP-QoS Gateway",
                "redirect_uris": [redirect_uri],
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"],
                "token_endpoint_auth_method": "none",
            }, timeout=15.0)
            if reg_resp.status_code in (200, 201):
                reg_data = reg_resp.json()
                client_id = reg_data.get("client_id") or ""
                if reg_data.get("client_secret"):
                    client_secret = reg_data["client_secret"]

        if not client_id:
            raise ValueError("OAuth client_id is required (server did not support dynamic registration)")

        verifier = secrets.token_urlsafe(48)
        state = secrets.token_urlsafe(24)
        with self._lock:
            rec.update({
                "auth_type": "oauth2",
                "grant_type": "authorization_code",
                "authorization_endpoint": auth_ep,
                "token_endpoint": tok_ep,
                "registration_endpoint": reg_ep,
                "client_id": client_id,
                "client_secret": client_secret,
            })
            self._entries[key] = rec
            self._save_locked()
            # Prune expired pending states (> 15 min)
            cutoff = time.time() - 900
            self._pending_oauth = {
                s: v for s, v in self._pending_oauth.items() if v.get("created", 0) >= cutoff
            }
            self._pending_oauth[state] = {
                "key": key,
                "verifier": verifier,
                "redirect_uri": redirect_uri,
                "token_endpoint": tok_ep,
                "client_id": client_id,
                "client_secret": client_secret,
                "created": time.time(),
            }

        params = {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "state": state,
            "code_challenge": _pkce_challenge(verifier),
            "code_challenge_method": "S256",
        }
        if rec.get("scopes"):
            params["scope"] = " ".join(rec["scopes"])
        sep = "&" if "?" in auth_ep else "?"
        return {"authorization_url": f"{auth_ep}{sep}{urlencode(params)}", "state": state}

    async def complete_oauth_callback(self, state: str, code: str, client: httpx.AsyncClient) -> dict:
        """Exchange authorization code + PKCE verifier for access/refresh tokens."""
        with self._lock:
            tx = self._pending_oauth.pop(state, None)
        if not tx:
            raise ValueError("invalid or expired OAuth state")
        tok_ep = tx["token_endpoint"]
        await security.recheck_upstream_url(tok_ep)
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": tx["redirect_uri"],
            "client_id": tx["client_id"],
            "code_verifier": tx["verifier"],
        }
        secret, _ = _resolve_secret_value(tx.get("client_secret"))
        if secret:
            form["client_secret"] = secret
        resp = await client.post(tok_ep, data=form, timeout=15.0)
        security.check_http_response_size(resp)
        if resp.status_code >= 400:
            raise RuntimeError(f"OAuth token exchange failed (HTTP {resp.status_code})")
        tok_data = resp.json()
        access_token = tok_data.get("access_token")
        if not access_token:
            raise RuntimeError("OAuth token response missing access_token")
        expires_in = float(tok_data.get("expires_in") or 3600)
        with self._lock:
            rec = dict(self._entries.get(tx["key"]) or {"auth_type": "oauth2"})
            rec["access_token"] = access_token
            if tok_data.get("refresh_token"):
                rec["refresh_token"] = tok_data["refresh_token"]
            rec["token_type"] = tok_data.get("token_type") or "Bearer"
            rec["expires_at"] = round(time.time() + max(10.0, expires_in), 3)
            rec["updated"] = round(time.time(), 3)
            self._entries[tx["key"]] = rec
            self._save_locked()
        return {"key": tx["key"], "summary": self.public_summary(tx["key"])}

    async def _refresh_oauth(self, key: str, rec: dict, client: httpx.AsyncClient, force: bool = False) -> str | None:
        now = time.time()
        acc = rec.get("access_token") or ""
        exp = float(rec.get("expires_at") or 0.0)
        if acc and not force and (exp == 0.0 or exp - now > 60.0):
            return acc

        tok_ep = rec.get("token_endpoint") or ""
        if not tok_ep:
            return acc or None
        await security.recheck_upstream_url(tok_ep)

        form: dict[str, str] | None = None
        if rec.get("refresh_token"):
            form = {
                "grant_type": "refresh_token",
                "refresh_token": rec["refresh_token"],
                "client_id": rec.get("client_id") or "",
            }
        elif rec.get("grant_type") == "client_credentials" and rec.get("client_id"):
            form = {
                "grant_type": "client_credentials",
                "client_id": rec["client_id"],
            }
            if rec.get("scopes"):
                form["scope"] = " ".join(rec["scopes"])

        if not form:
            return acc or None

        secret, missing = _resolve_secret_value(rec.get("client_secret"))
        if missing:
            raise RuntimeError(f"missing environment variable {missing} for OAuth client_secret")
        if secret:
            form["client_secret"] = secret

        resp = await client.post(tok_ep, data=form, timeout=15.0)
        security.check_http_response_size(resp)
        if resp.status_code >= 400:
            raise RuntimeError(f"OAuth token refresh failed (HTTP {resp.status_code})")
        tok_data = resp.json()
        new_acc = tok_data.get("access_token")
        if not new_acc:
            raise RuntimeError("OAuth refresh response missing access_token")
        expires_in = float(tok_data.get("expires_in") or 3600)
        with self._lock:
            cur = dict(self._entries.get(key) or rec)
            cur["access_token"] = new_acc
            if tok_data.get("refresh_token"):
                cur["refresh_token"] = tok_data["refresh_token"]
            cur["token_type"] = tok_data.get("token_type") or "Bearer"
            cur["expires_at"] = round(time.time() + max(10.0, expires_in), 3)
            cur["updated"] = round(time.time(), 3)
            self._entries[key] = cur
            self._save_locked()
        return new_acc

    async def headers_for(
        self,
        key: str | None,
        client: httpx.AsyncClient,
        *,
        force_refresh: bool = False,
    ) -> dict[str, str]:
        """Resolve outbound HTTP headers for an upstream request (never cached outside RAM)."""
        if not key:
            return {}
        with self._lock:
            rec = dict(self._entries.get(key.strip()) or {})
        if not rec:
            return {}
        atype = rec.get("auth_type", "none")
        if atype == "bearer":
            val, missing = _resolve_secret_value(rec.get("token"))
            if missing:
                raise RuntimeError(f"missing environment variable {missing} for upstream bearer auth")
            return {"authorization": f"Bearer {val}"} if val else {}
        if atype == "headers":
            out: dict[str, str] = {}
            for hk, hv in (rec.get("headers") or {}).items():
                val, missing = _resolve_secret_value(hv)
                if missing:
                    raise RuntimeError(f"missing environment variable {missing} for upstream header {hk}")
                if val:
                    out[hk] = val
            return out
        if atype == "oauth2":
            tok = await self._refresh_oauth(key.strip(), rec, client, force=force_refresh)
            if not tok:
                raise RuntimeError("OAuth 2.0 upstream authorization required")
            scheme = rec.get("token_type") or "Bearer"
            return {"authorization": f"{scheme} {tok}"}
        return {}
