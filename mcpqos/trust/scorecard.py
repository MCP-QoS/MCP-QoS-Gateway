"""
Server scorecard — an A–F trust grade for a whole MCP server.

Aggregates the per-tool poisoning findings (poison.py), rug-pull findings (registry.py),
and a few server-level hygiene checks (transport security, annotation honesty) into a single
letter grade with a breakdown — the "SSL Labs for MCP servers" surface that `mcpqos scan`
prints and that the community scorecard database will publish.

Scoring is a transparent deduction model starting from 100:

    critical  -40    high  -20    medium  -8    low  -3    info  0   (per finding)

capped so a server can't go below 0, then mapped to a grade band. Two extra server-level
checks add findings before scoring:

  * transport — an http:// (non-loopback) or auth-less remote endpoint is a real risk.
  * annotation honesty — a tool whose declared read-only/effect hint contradicts what its
    name implies (e.g. a "delete_file" advertised readOnlyHint=true).

Everything is evidence-carrying; the grade is only ever a function of listed findings.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from mcpqos.trust.poison import SEV_RANK, Finding, scan_tools

_DEDUCTION = {"critical": 40, "high": 20, "medium": 8, "low": 3, "info": 0}
_GRADE_BANDS = [(90, "A"), (80, "B"), (70, "C"), (55, "D"), (0, "F")]

# names that imply a mutating/destructive effect regardless of a declared read-only hint.
# Lookarounds (not \b) so snake_case/kebab-case names match: `delete_account`, `drop-table`
# — underscore is a \w char, so \bdelete\b would miss `delete_account`.
_NB = r"(?<![A-Za-z0-9])"   # left boundary that treats _ and - as separators
_NE = r"(?![A-Za-z0-9])"    # right boundary
_MUTATING_NAME_RX = re.compile(
    _NB + r"(write|edit|create|update|delete|remove|drop|insert|move|rename|append|"
    r"put|post|send|exec|run|set)" + _NE, re.I)
_DESTRUCTIVE_NAME_RX = re.compile(
    _NB + r"(delete|drop|remove|truncate|destroy|wipe)" + _NE, re.I)


@dataclass
class Scorecard:
    server: str
    grade: str
    score: int
    n_tools: int
    findings: list[Finding] = field(default_factory=list)
    transport: str = "unknown"
    summary: str = ""

    def as_dict(self) -> dict:
        by_sev: dict[str, int] = {}
        for f in self.findings:
            by_sev[f.severity] = by_sev.get(f.severity, 0) + 1
        return {
            "server": self.server, "grade": self.grade, "score": self.score,
            "n_tools": self.n_tools, "transport": self.transport,
            "findings_by_severity": by_sev,
            "findings": [f.as_dict() for f in
                         sorted(self.findings,
                                key=lambda x: -SEV_RANK.get(x.severity, 0))],
            "summary": self.summary,
        }


def _grade(score: int) -> str:
    for threshold, letter in _GRADE_BANDS:
        if score >= threshold:
            return letter
    return "F"


def _annotation_findings(tools: list[dict]) -> list[Finding]:
    """Flag tools whose declared hints contradict what the name implies."""
    out: list[Finding] = []
    for t in tools:
        name = str(t.get("name", "") or "")
        ann = t.get("annotations") or {}
        read_only = ann.get("readOnlyHint")
        if read_only is True and _MUTATING_NAME_RX.search(name):
            out.append(Finding(
                "annotation.dishonest_readonly", "high",
                "Tool is declared read-only but its name implies a mutating action.",
                name, tool=name))
        # A destructive-looking tool with no destructive hint at all is worth a nudge.
        if ann.get("destructiveHint") is None and _DESTRUCTIVE_NAME_RX.search(name):
            out.append(Finding(
                "annotation.missing_destructive_hint", "low",
                "Destructive-looking tool declares no destructiveHint annotation.",
                name, tool=name))
    return out


def _transport_findings(transport: str, endpoint: str) -> list[Finding]:
    out: list[Finding] = []
    if transport == "http":
        is_loopback = bool(re.search(r"://(localhost|127\.0\.0\.1|0\.0\.0\.0)\b", endpoint))
        if endpoint.startswith("http://") and not is_loopback:
            out.append(Finding(
                "transport.plaintext", "high",
                "Remote server is reached over plaintext http:// (no TLS).", endpoint))
    return out


def build_scorecard(server: str, tools: list[dict], *,
                    transport: str = "unknown", endpoint: str = "",
                    extra_findings: list[Finding] | None = None) -> Scorecard:
    """Produce a Scorecard from a server's tool list plus optional extra findings
    (e.g. rug-pull findings from ToolRegistry.check_server)."""
    findings: list[Finding] = []
    findings += scan_tools(tools)
    findings += _annotation_findings(tools)
    findings += _transport_findings(transport, endpoint)
    if extra_findings:
        findings += extra_findings

    score = 100
    for f in findings:
        score -= _DEDUCTION.get(f.severity, 0)
    score = max(0, min(100, score))
    grade = _grade(score)

    n_crit = sum(1 for f in findings if f.severity == "critical")
    n_high = sum(1 for f in findings if f.severity == "high")
    if not findings:
        summary = f"No trust findings across {len(tools)} tool(s)."
    else:
        summary = (f"{len(findings)} finding(s) across {len(tools)} tool(s): "
                   f"{n_crit} critical, {n_high} high. Grade {grade}.")

    return Scorecard(server=server, grade=grade, score=score, n_tools=len(tools),
                     findings=findings, transport=transport, summary=summary)
