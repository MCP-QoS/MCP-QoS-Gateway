"""
Runtime Agent Identity & Token Registry (`~/.mcpqos/agents.json`).

Complements env-based S1 auth (`MCPQOS_AGENT_TOKENS`, `MCPQOS_AGENT_SIGNING_KEY`) with
operator-managed agent identities and revocable bearer/X-Agent-Token credentials:
  - Tokens are hashed with SHA-256 before persistence; plaintext is shown once at mint time.
  - Supports global `require_auth` enforcement AND protects registered agents with active
    tokens from impersonation by unauthenticated callers even in mixed mode.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time

AGENTS_PATH = os.environ.get(
    "MCPQOS_AGENTS_PATH",
    os.path.join(os.path.expanduser("~"), ".mcpqos", "agents.json"),
)

VALID_TIERS = {"interactive", "batch", "background"}


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class AgentRegistry:
    """Thread-safe persisted registry of verified agent identities and their hashed tokens."""

    def __init__(self, path: str | None = None):
        self._path = path or os.environ.get("MCPQOS_AGENTS_PATH", AGENTS_PATH)
        self._lock = threading.Lock()
        self._require_auth: bool = False
        self._agents: dict[str, dict] = {}
        self._updated: float = 0.0
        self._last_touch_save: float = 0.0

    def load(self) -> None:
        try:
            with open(self._path, encoding="utf-8") as fh:
                data = json.load(fh) or {}
        except (OSError, json.JSONDecodeError):
            return
        with self._lock:
            self._require_auth = bool(data.get("require_auth", False))
            raw_agents = data.get("agents") or {}
            if isinstance(raw_agents, dict):
                self._agents = {
                    str(k).strip(): dict(v)
                    for k, v in raw_agents.items()
                    if str(k).strip() and isinstance(v, dict)
                }
            self._updated = float(data.get("updated") or 0.0)

    def _save_locked(self) -> None:
        self._updated = round(time.time(), 3)
        payload = {
            "require_auth": self._require_auth,
            "agents": self._agents,
            "updated": self._updated,
        }
        try:
            os.makedirs(os.path.dirname(self._path) or ".", exist_ok=True)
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

    @property
    def require_auth(self) -> bool:
        with self._lock:
            return self._require_auth

    def set_require_auth(self, value: bool) -> bool:
        with self._lock:
            self._require_auth = bool(value)
            self._save_locked()
            return self._require_auth

    def upsert_agent(
        self,
        agent_id: str,
        *,
        description: str = "",
        default_tier: str | None = None,
    ) -> dict:
        aid = (agent_id or "").strip()
        if not aid:
            raise ValueError("agent_id is required")
        tier = (default_tier or "").strip().lower() or None
        if tier is not None and tier not in VALID_TIERS:
            raise ValueError(f"invalid default_tier {tier!r}")
        now = round(time.time(), 3)
        with self._lock:
            rec = self._agents.get(aid)
            if rec is None:
                rec = {
                    "agent_id": aid,
                    "description": description.strip(),
                    "default_tier": tier,
                    "created_ts": now,
                    "tokens": [],
                }
                self._agents[aid] = rec
            else:
                if description is not None:
                    rec["description"] = description.strip()
                if default_tier is not None:
                    rec["default_tier"] = tier
            self._save_locked()
            return self._public_agent_locked(aid, rec)

    def delete_agent(self, agent_id: str) -> bool:
        with self._lock:
            removed = self._agents.pop((agent_id or "").strip(), None) is not None
            if removed:
                self._save_locked()
            return removed

    def mint_token(
        self,
        agent_id: str,
        *,
        label: str = "",
        ttl_hours: float | None = None,
    ) -> dict:
        aid = (agent_id or "").strip()
        if not aid:
            raise ValueError("agent_id is required")
        now = round(time.time(), 3)
        expires_at = round(now + float(ttl_hours) * 3600.0, 3) if ttl_hours and ttl_hours > 0 else None
        raw_token = f"mqs_ag_{secrets.token_urlsafe(24)}"
        token_id = f"tok_{secrets.token_hex(6)}"
        entry = {
            "id": token_id,
            "label": (label or "default").strip(),
            "prefix": raw_token[:14],
            "sha256": _hash_token(raw_token),
            "created_ts": now,
            "expires_at": expires_at,
            "revoked_at": None,
            "last_used_ts": None,
        }
        with self._lock:
            rec = self._agents.setdefault(aid, {
                "agent_id": aid,
                "description": "",
                "default_tier": None,
                "created_ts": now,
                "tokens": [],
            })
            rec.setdefault("tokens", []).append(entry)
            self._save_locked()
        return {
            "agent_id": aid,
            "token_id": token_id,
            "label": entry["label"],
            "prefix": entry["prefix"],
            "expires_at": expires_at,
            "token": raw_token,  # shown once on creation
        }

    def revoke_token(self, agent_id: str, token_id: str) -> bool:
        aid = (agent_id or "").strip()
        tid = (token_id or "").strip()
        with self._lock:
            rec = self._agents.get(aid)
            if not rec:
                return False
            changed = False
            for tok in rec.get("tokens") or []:
                if tok.get("id") == tid and tok.get("revoked_at") is None:
                    tok["revoked_at"] = round(time.time(), 3)
                    changed = True
            if changed:
                self._save_locked()
            return changed

    @staticmethod
    def _is_active(tok: dict, now: float) -> bool:
        if tok.get("revoked_at") is not None:
            return False
        exp = tok.get("expires_at")
        if exp is not None and now >= float(exp):
            return False
        return True

    def has_active_tokens(self, agent_id: str | None) -> bool:
        if not agent_id:
            return False
        now = time.time()
        with self._lock:
            rec = self._agents.get(agent_id.strip())
            if not rec:
                return False
            return any(self._is_active(t, now) for t in (rec.get("tokens") or []))

    def is_registered(self, agent_id: str | None) -> bool:
        if not agent_id:
            return False
        with self._lock:
            return agent_id.strip() in self._agents

    def verify_token(self, raw_token: str) -> str | None:
        if not raw_token or not raw_token.startswith("mqs_ag_"):
            return None
        digest = _hash_token(raw_token)
        now = time.time()
        matched_agent: str | None = None
        with self._lock:
            for aid, rec in self._agents.items():
                for tok in rec.get("tokens") or []:
                    expected = tok.get("sha256") or ""
                    if expected and hmac.compare_digest(digest, expected) and self._is_active(tok, now):
                        tok["last_used_ts"] = round(now, 3)
                        matched_agent = aid
            if matched_agent is not None and now - self._last_touch_save >= 30.0:
                self._last_touch_save = now
                self._save_locked()
        return matched_agent

    def _public_agent_locked(self, aid: str, rec: dict) -> dict:
        now = time.time()
        tokens = []
        active_count = 0
        for tok in rec.get("tokens") or []:
            active = self._is_active(tok, now)
            if active:
                active_count += 1
            tokens.append({
                "id": tok.get("id"),
                "label": tok.get("label"),
                "prefix": tok.get("prefix"),
                "created_ts": tok.get("created_ts"),
                "expires_at": tok.get("expires_at"),
                "revoked_at": tok.get("revoked_at"),
                "last_used_ts": tok.get("last_used_ts"),
                "active": active,
            })
        return {
            "agent_id": aid,
            "description": rec.get("description") or "",
            "default_tier": rec.get("default_tier"),
            "created_ts": rec.get("created_ts"),
            "active_tokens": active_count,
            "tokens": tokens,
        }

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "require_auth": self._require_auth,
                "agents": [self._public_agent_locked(aid, rec) for aid, rec in sorted(self._agents.items())],
                "updated": self._updated,
            }
