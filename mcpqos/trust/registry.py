"""
Tool-definition pinning — "rug pull" detection.

An MCP server can change a tool's definition *after* the agent has approved it. The agent
trusted the tool it saw on day one; on day two the same tool name ships a new description
(now carrying a poisoned instruction) or a widened schema. This is the MCP "rug pull" /
time-of-check-to-time-of-use attack, and nothing in the base protocol pins the definition.

This module records a fingerprint of every tool the first time it is seen (per server) and
flags any later change. The fingerprint is a SHA-256 over the *semantically meaningful*
parts of the definition — name, description, and input schema — mirroring the SHA-1 dedup
key the QoS classifier already uses, so the approach is consistent across the codebase.

Pins persist as a small JSON file (TRUST_PIN_PATH, default results/trust/trust_pins.json) so the
detection survives restarts. Each check returns findings compatible with poison.Finding.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading

from mcpqos.trust.poison import Finding


def fingerprint(tool: dict) -> str:
    """Stable SHA-256 over the trust-relevant fields of a tool definition."""
    payload = {
        "name": tool.get("name", ""),
        "description": tool.get("description", "") or "",
        "inputSchema": tool.get("inputSchema") or tool.get("input_schema") or {},
    }
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()


class ToolRegistry:
    """Pins tool fingerprints per server and detects drift.

    Not a security boundary on its own — it makes *change* observable so the policy layer
    can react (re-review, drop score, quarantine).
    """

    def __init__(self, path: str | None = None) -> None:
        self.path = path or os.environ.get("TRUST_PIN_PATH", "results/trust/trust_pins.json")
        self._lock = threading.Lock()
        self._pins: dict[str, dict[str, str]] = {}  # server -> {tool_name: fingerprint}
        self._load()

    def _load(self) -> None:
        try:
            with open(self.path, encoding="utf-8") as fh:
                self._pins = json.load(fh)
        except (FileNotFoundError, json.JSONDecodeError):
            self._pins = {}

    def _save(self) -> None:
        d = os.path.dirname(self.path)
        if d:
            os.makedirs(d, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self._pins, fh, indent=2, sort_keys=True)
        os.replace(tmp, self.path)

    def check_server(self, server: str, tools: list[dict]) -> list[Finding]:
        """Compare the current tool set for `server` against pinned fingerprints.

        First sighting of a tool is pinned silently (no finding). A changed fingerprint
        yields a high-severity 'rugpull.tool_changed'; a tool that vanished yields a
        low-severity note; brand-new tools after the first sight are info-level.
        Returns findings and persists the updated pin set.
        """
        findings: list[Finding] = []
        with self._lock:
            known = self._pins.get(server, {})
            seen_before = bool(known)
            current: dict[str, str] = {}

            for t in tools:
                name = str(t.get("name", "") or "")
                fp = fingerprint(t)
                current[name] = fp
                if name in known:
                    if known[name] != fp:
                        findings.append(Finding(
                            "rugpull.tool_changed", "high",
                            "Tool definition changed since it was first pinned "
                            "(possible rug-pull).",
                            f"{name}: {known[name][:12]}… -> {fp[:12]}…", tool=name))
                elif seen_before:
                    findings.append(Finding(
                        "rugpull.tool_added", "info",
                        "New tool appeared after the server was first pinned.",
                        name, tool=name))

            for name in known:
                if name not in current:
                    findings.append(Finding(
                        "rugpull.tool_removed", "low",
                        "Previously pinned tool is no longer advertised.", name, tool=name))

            self._pins[server] = current
            self._save()
        return findings

    def pinned_servers(self) -> list[str]:
        with self._lock:
            return sorted(self._pins.keys())

    def forget(self, server: str) -> None:
        """Drop pins for a server (e.g. after an intentional, reviewed update)."""
        with self._lock:
            self._pins.pop(server, None)
            self._save()
