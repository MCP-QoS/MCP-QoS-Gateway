"""
Agent → tool assignments (authorization + tier binding) for the gateway.

The research proxy read the QoS *tier* straight off the `X-Agent-Tier` request header and
had no notion of *which agent* may call *which tool*. For a real multi-agent gateway that is
two gaps:

  1. Authorization — any connected client could call any fronted tool.
  2. Tier trust — a client could self-declare `interactive` to jump the WFQ queue.

This module closes both with a small persisted table of **bindings**: for a given agent
(the MCP `clientInfo.name`) and tool, an operator assigns a QoS **tier**. The gateway then:

  * derives the effective tier from the binding (the client-declared tier header no longer
    decides it — but the agent *name* the binding is keyed on is still self-reported, so this
    only prevents self-promotion once caller identity is authenticated upstream), and
  * (when `enforce` is on) admits only agent→tool pairs that have an explicit binding.

Backward-compatible by design. With no bindings and `enforce` off it is a no-op: the proxy
falls back to the header-derived tier exactly as before, so every existing experiment and the
load generator behave identically. Only an agent you have *explicitly* bound gets its tier
overridden, and the allowlist only bites once you flip `enforce` on.

Persisted to `~/.mcpqos/assignments.json` (atomic write) so bindings survive a restart.
"""
from __future__ import annotations

import json
import os
import threading
import time

VALID_TIERS = {"interactive", "batch", "background"}

ASSIGNMENTS_PATH = os.environ.get(
    "MCPQOS_ASSIGNMENTS_PATH",
    os.path.join(os.path.expanduser("~"), ".mcpqos", "assignments.json"))


class AssignmentStore:
    """Thread-safe (GIL + a lock around mutations) store of agent→tool→tier bindings.

    Shape on disk:
        {
          "enforce": false,
          "bindings": { "<agent>": { "<tool>": "<tier>" } },
          "agent_defaults": { "<agent>": "<tier>" },
          "updated": <epoch_s>
        }
    """

    def __init__(self, path: str = ASSIGNMENTS_PATH):
        self._path = path
        self._lock = threading.Lock()
        self._enforce: bool = False
        self._bindings: dict[str, dict[str, str]] = {}
        self._agent_defaults: dict[str, str] = {}
        self._updated: float = 0.0

    # ------------------------------------------------------------------ persistence
    def load(self) -> None:
        try:
            with open(self._path, encoding="utf-8") as fh:
                data = json.load(fh) or {}
        except (OSError, json.JSONDecodeError):
            return
        with self._lock:
            self._enforce = bool(data.get("enforce", False))
            self._bindings = {
                a: {t: v for t, v in (tools or {}).items() if v in VALID_TIERS}
                for a, tools in (data.get("bindings") or {}).items()}
            self._agent_defaults = {
                a: v for a, v in (data.get("agent_defaults") or {}).items()
                if v in VALID_TIERS}
            self._updated = float(data.get("updated") or 0.0)

    def _save_locked(self) -> None:
        self._updated = round(time.time(), 3)
        payload = {"enforce": self._enforce, "bindings": self._bindings,
                   "agent_defaults": self._agent_defaults, "updated": self._updated}
        try:
            os.makedirs(os.path.dirname(self._path) or ".", exist_ok=True)
            tmp = self._path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(payload, fh)
            os.replace(tmp, self._path)
        except OSError:
            pass

    # ------------------------------------------------------------------ resolution (hot path)
    def resolve_tier(self, agent: str, tool: str, header_tier: str) -> str:
        """Effective QoS tier for this call. An explicit binding (or per-agent default) is
        authoritative and overrides the client-supplied header. Caveat: `agent` is a self-reported
        label (X-Agent-Name / clientInfo.name), so a client can still claim another agent's
        bindings until identity is authenticated upstream. With no binding for this agent we fall back to `header_tier`, which
        preserves the exact pre-assignment behaviour (the load generator, existing experiments)."""
        with self._lock:
            tier = (self._bindings.get(agent) or {}).get(tool)
            if tier in VALID_TIERS:
                return tier
            adef = self._agent_defaults.get(agent)
            if adef in VALID_TIERS:
                return adef
        return header_tier if header_tier in VALID_TIERS else "interactive"

    def is_allowed(self, agent: str, tool: str) -> bool:
        """Authorization gate. Off (enforce=False) → everything allowed (no behaviour change).
        On → only agent→tool pairs with an explicit binding are admitted."""
        with self._lock:
            if not self._enforce:
                return True
            return tool in (self._bindings.get(agent) or {})

    def has_binding(self, agent: str, tool: str) -> bool:
        with self._lock:
            return tool in (self._bindings.get(agent) or {})

    # ------------------------------------------------------------------ mutations
    def set_binding(self, agent: str, tool: str, tier: str | None) -> None:
        """Upsert a binding, or clear it when tier is None/empty."""
        agent = (agent or "").strip()
        tool = (tool or "").strip()
        if not agent or not tool:
            raise ValueError("agent and tool are required")
        with self._lock:
            if not tier:  # clear
                if agent in self._bindings:
                    self._bindings[agent].pop(tool, None)
                    if not self._bindings[agent]:
                        del self._bindings[agent]
            else:
                if tier not in VALID_TIERS:
                    raise ValueError(f"invalid tier {tier!r}")
                self._bindings.setdefault(agent, {})[tool] = tier
            self._save_locked()

    def set_config(self, *, enforce: bool | None = None,
                   agent_defaults: dict[str, str] | None = None) -> None:
        with self._lock:
            if enforce is not None:
                self._enforce = bool(enforce)
            if agent_defaults is not None:
                self._agent_defaults = {
                    a: v for a, v in agent_defaults.items() if v in VALID_TIERS}
            self._save_locked()

    # ------------------------------------------------------------------ read model (for the API/UI)
    def snapshot(self) -> dict:
        with self._lock:
            return {
                "enforce": self._enforce,
                "bindings": {a: dict(t) for a, t in self._bindings.items()},
                "agent_defaults": dict(self._agent_defaults),
                "updated": self._updated,
            }
