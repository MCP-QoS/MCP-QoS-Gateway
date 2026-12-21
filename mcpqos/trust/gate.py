"""
Runtime trust gate — the proxy's single entry point into the trust layer.

The data-plane proxy (dataplane/proxy.py) calls exactly two functions from here so the
trust logic stays out of the hot path's control flow:

    inspect_tools_list(server, tools)  — on `tools/list`: poison-scan + rug-pull-pin the
        advertised tools, returning findings and an optional filtered tool list (with
        blocked tools removed under a strict posture).
    inspect_call(tool, arguments, effect_class)  — on `tools/call`: score the call and
        return a policy Decision the proxy enforces (allow / review / block).

All of this is gated by TRUST_ENABLED (default off) at the proxy, so when the trust layer
is disabled these are never called and the QoS experiments run byte-for-byte as before.
State (the rug-pull registry) is process-local and lazy so importing the module is cheap.
"""
from __future__ import annotations

import os

from mcpqos.trust.poison import Finding, scan_tools
from mcpqos.trust.policy import Decision, decide
from mcpqos.trust.registry import ToolRegistry
from mcpqos.trust.risk import RiskAssessment, assess_call

_registry: ToolRegistry | None = None


def _reg() -> ToolRegistry:
    global _registry
    if _registry is None:
        _registry = ToolRegistry()
    return _registry


def _allowed_roots() -> list[str] | None:
    raw = os.environ.get("TRUST_ALLOWED_ROOTS", "")
    roots = [r for r in raw.split(":") if r]
    return roots or None


def inspect_tools_list(server: str, tools: list[dict],
                       drop_blocked: bool | None = None) -> tuple[list[Finding], list[dict]]:
    """Scan + pin an advertised tool list. Returns (findings, tools_to_expose).

    Under the 'strict' posture (or drop_blocked=True) tools that carry a critical poisoning
    finding are withheld from the agent entirely; otherwise all tools pass through and the
    findings are advisory (logged / surfaced on the scorecard).
    """
    findings = list(scan_tools(tools))
    findings += _reg().check_server(server, tools)

    if drop_blocked is None:
        drop_blocked = (os.environ.get("TRUST_MODE", "monitor").lower() == "strict")
    if not drop_blocked:
        return findings, tools

    critical_tools = {f.tool for f in findings if f.severity == "critical" and f.tool}
    exposed = [t for t in tools if str(t.get("name", "")) not in critical_tools]
    return findings, exposed


def inspect_call(tool: str, arguments: dict, effect_class: str = "READ",
                 approval_available: bool = False) -> tuple[RiskAssessment, Decision]:
    """Score a call and resolve the enforcement decision for the current posture."""
    risk = assess_call(tool, arguments or {}, effect_class=effect_class,
                       allowed_roots=_allowed_roots())
    decision = decide(risk.label, approval_available=approval_available)
    return risk, decision
