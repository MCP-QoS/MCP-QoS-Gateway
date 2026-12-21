"""
trust/ — the MCP-QoS trust & safety layer.

MCP-QoS already sits in the request path as a payload-semantic proxy: it decodes every
JSON-RPC `tools/call`, classifies it, and can admit / delay / drop it. That same vantage
point — one gateway that sees the *typed* call, not just bytes — is exactly what a security
layer needs. This package adds, alongside the QoS controller:

    poison    — static scan of a tool's name/description/schema for prompt-injection and
                tool-poisoning ("ignore previous instructions", hidden unicode, exfil hints).
    risk      — per-call runtime risk scoring (destructive ops, secrets in arguments,
                path traversal, SQL writes through a read-only tool, external exfil URLs).
    registry  — tool-definition pinning: hash each tool on first sight and flag silent
                changes later (the MCP "rug pull" attack).
    scorecard — aggregate findings into an A–F grade for a whole server (SSL-Labs style).
    policy    — turn a risk label into an enforcement decision (allow / review / block).
    scanner   — connect to an MCP server (stdio or HTTP), list its tools, and produce a
                scorecard; the engine behind `mcpqos scan`.

Design contract: this layer is *additive and opt-in*. The QoS data plane and every
experiment behave identically unless `TRUST_ENABLED=1`, so none of the paper's measured
results are affected. Nothing here fabricates a verdict it cannot evidence — each finding
carries the concrete text or argument that triggered it.
"""
from __future__ import annotations

from mcpqos.trust.poison import Finding, scan_tool, scan_tools
from mcpqos.trust.policy import Decision, decide
from mcpqos.trust.registry import ToolRegistry
from mcpqos.trust.risk import RiskAssessment, assess_call
from mcpqos.trust.scorecard import Scorecard, build_scorecard

__all__ = [
    "Finding", "scan_tool", "scan_tools",
    "RiskAssessment", "assess_call",
    "ToolRegistry",
    "Scorecard", "build_scorecard",
    "Decision", "decide",
]
