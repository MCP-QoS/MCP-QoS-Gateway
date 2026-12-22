"""
Configurable Backend & Tool Policies for the MCP-QoS gateway.

The baseline research classifier (`dataplane/classifier.py`) maps a small set of static
reference tools and keeps arbitrary or namespaced tools on `backend="unknown"`. That module
stays untouched for research-packaging compatibility; this store layers operator policies
and safe per-upstream backend isolation on top in `proxy.py`:

  1. Explicit per-tool override (exact exposed name or underlying real tool name).
  2. Explicit upstream policy (maps all tools on a connected server to a chosen `backend_id`,
     enabling shared backend groups across servers, custom admission caps, and defaults).
  3. Baseline static match (`classifier.BACKEND`) when un-namespaced and known.
  4. Safe per-upstream default (`upstream:<slug>`) for unrecognised or namespaced custom tools
     so unrelated servers never share a single `unknown` admission gate, plus MCP annotation
     hints (`readOnlyHint`, `destructiveHint`, `openWorldHint`) when provided by the server.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import threading
import time

from mcpqos.dataplane import classifier

VALID_TIERS = {"interactive", "batch", "background"}
VALID_COSTS = {"S", "M", "L"}
VALID_EFFECTS = {"READ", "WRITE", "EXTERNAL"}
VALID_QUEUE_POLICIES = {"wfq"}

POLICIES_PATH = os.environ.get(
    "MCPQOS_POLICIES_PATH",
    os.path.join(os.path.expanduser("~"), ".mcpqos", "policies.json"),
)


def _slug(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", value.strip()).strip("_").lower() or "server"


def default_backend_for_upstream(upstream_name: str) -> str:
    return f"upstream:{_slug(upstream_name)}"


def _clean_optional_str(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _validate_policy_fields(data: dict) -> dict:
    out: dict = {}
    if "backend_id" in data:
        bid = _clean_optional_str(data.get("backend_id"))
        if bid is not None:
            out["backend_id"] = bid
    if "admission_cap" in data and data.get("admission_cap") is not None and data.get("admission_cap") != "":
        cap = int(data["admission_cap"])
        if cap < 1:
            raise ValueError("admission_cap must be >= 1")
        out["admission_cap"] = cap
    if "default_tier" in data:
        tier = _clean_optional_str(data.get("default_tier"))
        if tier is not None:
            tier = tier.lower()
            if tier not in VALID_TIERS:
                raise ValueError(f"invalid default_tier {tier!r}")
            out["default_tier"] = tier
    if "cost_class" in data:
        cost = _clean_optional_str(data.get("cost_class"))
        if cost is not None:
            cost = cost.upper()
            if cost not in VALID_COSTS:
                raise ValueError(f"invalid cost_class {cost!r} (expected S|M|L)")
            out["cost_class"] = cost
    if "effect_class" in data:
        effect = _clean_optional_str(data.get("effect_class"))
        if effect is not None:
            effect = effect.upper()
            if effect not in VALID_EFFECTS:
                raise ValueError(f"invalid effect_class {effect!r} (expected READ|WRITE|EXTERNAL)")
            out["effect_class"] = effect
    if "queue_policy" in data:
        qp = _clean_optional_str(data.get("queue_policy"))
        if qp is not None:
            qp = qp.lower()
            if qp not in VALID_QUEUE_POLICIES:
                raise ValueError(f"invalid queue_policy {qp!r}")
            out["queue_policy"] = qp
    if "dedup_eligible" in data and data.get("dedup_eligible") is not None:
        out["dedup_eligible"] = bool(data["dedup_eligible"])
    return out


class PolicyStore:
    """Thread-safe store of per-upstream and per-tool QoS classification policies."""

    def __init__(self, path: str | None = None):
        self._path = path or os.environ.get("MCPQOS_POLICIES_PATH", POLICIES_PATH)
        self._lock = threading.Lock()
        self._upstreams: dict[str, dict] = {}
        self._tools: dict[str, dict] = {}
        self._updated: float = 0.0

    def load(self) -> None:
        try:
            with open(self._path, encoding="utf-8") as fh:
                data = json.load(fh) or {}
        except (OSError, json.JSONDecodeError):
            return
        ups: dict[str, dict] = {}
        for name, cfg in (data.get("upstreams") or {}).items():
            if isinstance(cfg, dict) and str(name).strip():
                try:
                    cleaned = _validate_policy_fields(cfg)
                    if cleaned:
                        ups[str(name).strip()] = cleaned
                except ValueError:
                    continue
        tools: dict[str, dict] = {}
        for name, cfg in (data.get("tools") or {}).items():
            if isinstance(cfg, dict) and str(name).strip():
                try:
                    cleaned = _validate_policy_fields(cfg)
                    if cleaned:
                        tools[str(name).strip()] = cleaned
                except ValueError:
                    continue
        with self._lock:
            self._upstreams = ups
            self._tools = tools
            self._updated = float(data.get("updated") or 0.0)

    def _save_locked(self) -> None:
        self._updated = round(time.time(), 3)
        payload = {
            "upstreams": self._upstreams,
            "tools": self._tools,
            "updated": self._updated,
        }
        try:
            os.makedirs(os.path.dirname(self._path) or ".", exist_ok=True)
            tmp = self._path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
            os.replace(tmp, self._path)
        except OSError:
            pass

    def set_upstream_policy(self, upstream_name: str, policy: dict | None) -> dict | None:
        name = (upstream_name or "").strip()
        if not name:
            raise ValueError("upstream name is required")
        cleaned = _validate_policy_fields(policy or {}) if policy else {}
        with self._lock:
            if not cleaned:
                self._upstreams.pop(name, None)
                saved = None
            else:
                self._upstreams[name] = cleaned
                saved = dict(cleaned)
            self._save_locked()
            return saved

    def set_tool_policy(self, tool_name: str, policy: dict | None) -> dict | None:
        tool = (tool_name or "").strip()
        if not tool:
            raise ValueError("tool name is required")
        cleaned = _validate_policy_fields(policy or {}) if policy else {}
        with self._lock:
            if not cleaned:
                self._tools.pop(tool, None)
                saved = None
            else:
                self._tools[tool] = cleaned
                saved = dict(cleaned)
            self._save_locked()
            return saved

    def delete_upstream_policy(self, upstream_name: str) -> bool:
        with self._lock:
            removed = self._upstreams.pop((upstream_name or "").strip(), None) is not None
            if removed:
                self._save_locked()
            return removed

    def delete_tool_policy(self, tool_name: str) -> bool:
        with self._lock:
            removed = self._tools.pop((tool_name or "").strip(), None) is not None
            if removed:
                self._save_locked()
            return removed

    def configured_caps(self) -> dict[str, int]:
        """Return `{backend_id: cap}` pairs declared in upstream/tool policies."""
        caps: dict[str, int] = {}
        with self._lock:
            for up_name, cfg in self._upstreams.items():
                cap = cfg.get("admission_cap")
                if isinstance(cap, int) and cap > 0:
                    bid = cfg.get("backend_id") or default_backend_for_upstream(up_name)
                    caps[bid] = cap
            for cfg in self._tools.values():
                cap = cfg.get("admission_cap")
                bid = cfg.get("backend_id")
                if isinstance(cap, int) and cap > 0 and bid:
                    caps[bid] = cap
        return caps

    def resolve(
        self,
        base: classifier.Classification,
        *,
        explicit_header_tier: str | None = None,
        upstream_name: str | None = None,
        real_tool: str | None = None,
        tool_meta: dict | None = None,
        args: dict | None = None,
    ) -> tuple[classifier.Classification, str]:
        """Resolve effective Classification and `policy_source` (`override|upstream|static|auto`)."""
        with self._lock:
            t_override = dict(
                self._tools.get(base.tool)
                or (real_tool and self._tools.get(real_tool))
                or {}
            )
            up_cfg = dict(self._upstreams.get(upstream_name or "") or {})

        backend_id = base.backend_id
        cost_class = base.cost_class
        effect_class = base.effect_class
        policy_source = "static" if base.tool in classifier.BACKEND else "auto"

        # 1. Inference from MCP tool annotations when static maps do not cover this tool.
        ann = (tool_meta or {}).get("annotations") if isinstance(tool_meta, dict) else None
        if isinstance(ann, dict) and base.tool not in classifier.EFFECT:
            if ann.get("destructiveHint") is True:
                effect_class = "WRITE"
            elif ann.get("openWorldHint") is True and ann.get("readOnlyHint") is not True:
                effect_class = "EXTERNAL"
            elif ann.get("readOnlyHint") is True:
                effect_class = "READ"

        # 2. Safe per-upstream backend isolation for unrecognised or namespaced tools.
        if upstream_name and (base.tool not in classifier.BACKEND):
            backend_id = default_backend_for_upstream(upstream_name)
            policy_source = "auto"

        # 3. Upstream-level policy.
        if up_cfg:
            if up_cfg.get("backend_id"):
                backend_id = up_cfg["backend_id"]
                policy_source = "upstream"
            if up_cfg.get("cost_class") and base.tool not in classifier.COST:
                cost_class = up_cfg["cost_class"]
                if policy_source == "auto":
                    policy_source = "upstream"
            if up_cfg.get("effect_class") and base.tool not in classifier.EFFECT:
                effect_class = up_cfg["effect_class"]
                if policy_source == "auto":
                    policy_source = "upstream"

        # 4. Explicit per-tool override always wins over static/upstream rules.
        if t_override:
            if t_override.get("backend_id"):
                backend_id = t_override["backend_id"]
            if t_override.get("cost_class"):
                cost_class = t_override["cost_class"]
            if t_override.get("effect_class"):
                effect_class = t_override["effect_class"]
            policy_source = "override"

        # 5. Default tier (used only when no explicit X-Agent-Tier header was passed;
        # AssignmentStore still has highest precedence afterward in proxy.py).
        header_valid = explicit_header_tier if explicit_header_tier in VALID_TIERS else None
        tier = (
            header_valid
            or t_override.get("default_tier")
            or up_cfg.get("default_tier")
            or base.tier
        )

        # 6. Dedup key honors updated effect_class or explicit dedup_eligible flag.
        dedup_eligible = t_override.get("dedup_eligible")
        if dedup_eligible is False:
            dedup_key = None
        elif dedup_eligible is True or effect_class == "READ":
            if base.dedup_key is not None and effect_class == base.effect_class:
                dedup_key = base.dedup_key
            else:
                norm = json.dumps(args or {}, sort_keys=True, separators=(",", ":"))
                dedup_key = hashlib.sha1(f"{base.tool}:{norm}".encode()).hexdigest()[:16]
        else:
            dedup_key = None

        return (
            dataclasses.replace(
                base,
                tier=tier,
                cost_class=cost_class,
                effect_class=effect_class,
                backend_id=backend_id,
                dedup_key=dedup_key,
            ),
            policy_source,
        )

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "upstreams": {k: dict(v) for k, v in self._upstreams.items()},
                "tools": {k: dict(v) for k, v in self._tools.items()},
                "updated": self._updated,
            }
