"""
SLOs & Alerting Engine (`~/.mcpqos/alerts.json`).

Evaluates rolling window telemetry, gate saturation, upstream health, and tool-definition drift
against operator-configured SLO targets. Supports active / acknowledged / resolved states and
optional SSRF-validated webhook notifications.
"""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import threading
import time

import httpx

from mcpqos.dataplane import admin_guard

ALERTS_PATH = os.environ.get(
    "MCPQOS_ALERTS_PATH",
    os.path.join(os.path.expanduser("~"), ".mcpqos", "alerts.json"),
)

DEFAULT_RULES = {
    "interactive_p95_ms": 500.0,
    "interactive_p99_ms": 1000.0,
    "max_queue_wait_ms": 250.0,
    "backend_utilization_pct": 90.0,
    "error_rate_pct": 10.0,
    "upstream_disconnect": True,
    "tool_drift": True,
    "window_s": 60.0,
    "webhook_url": "",
}


def _quantile(xs: list[float], q: float) -> float:
    if not xs:
        return 0.0
    idx = min(len(xs) - 1, int(round(q * (len(xs) - 1))))
    return xs[idx]


class AlertEngine:
    """Thread-safe SLO evaluator, incident tracker, and optional webhook notifier."""

    def __init__(self, path: str | None = None):
        self._path = path or os.environ.get("MCPQOS_ALERTS_PATH", ALERTS_PATH)
        self._lock = threading.Lock()
        self._rules: dict = dict(DEFAULT_RULES)
        self._active: dict[str, dict] = {}     # key -> active/acknowledged incident
        self._history: list[dict] = []          # resolved or past incidents (max 200)
        self._updated: float = 0.0

    def load(self) -> None:
        try:
            with open(self._path, encoding="utf-8") as fh:
                data = json.load(fh) or {}
        except (OSError, json.JSONDecodeError):
            return
        with self._lock:
            rules = data.get("rules") or {}
            for k, default in DEFAULT_RULES.items():
                if k in rules:
                    if isinstance(default, bool):
                        self._rules[k] = bool(rules[k])
                    elif isinstance(default, float):
                        try:
                            self._rules[k] = max(0.0, float(rules[k]))
                        except (TypeError, ValueError):
                            pass
                    else:
                        self._rules[k] = str(rules[k] or "").strip()
            self._active = dict(data.get("active") or {})
            self._history = list(data.get("history") or [])[-200:]
            self._updated = float(data.get("updated") or 0.0)

    def _save_locked(self) -> None:
        self._updated = round(time.time(), 3)
        payload = {
            "rules": self._rules,
            "active": self._active,
            "history": self._history[-200:],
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

    def rules(self) -> dict:
        with self._lock:
            return dict(self._rules)

    def update_rules(self, patch: dict) -> dict:
        if "webhook_url" in patch:
            url = str(patch.get("webhook_url") or "").strip()
            if url:
                admin_guard.check_http_upstream(url)
        with self._lock:
            for k, default in DEFAULT_RULES.items():
                if k not in patch:
                    continue
                val = patch[k]
                if isinstance(default, bool):
                    self._rules[k] = bool(val)
                elif isinstance(default, float):
                    num = float(val)
                    if num < 0:
                        raise ValueError(f"{k} must be >= 0")
                    self._rules[k] = num
                else:
                    self._rules[k] = str(val or "").strip()
            self._save_locked()
            return dict(self._rules)

    def acknowledge(self, alert_id: str) -> dict | None:
        now = round(time.time(), 3)
        with self._lock:
            for alert in self._active.values():
                if alert.get("id") == alert_id:
                    alert["status"] = "acknowledged"
                    alert["acknowledged_ts"] = now
                    self._save_locked()
                    return dict(alert)
            return None

    def evaluate(
        self,
        *,
        window_rows: list[tuple],
        gates: dict[str, dict],
        upstreams: list[dict],
    ) -> tuple[dict, list[dict]]:
        """Evaluate rules against current state; returns `(slo_summary, newly_fired_alerts)`."""
        now = time.time()
        with self._lock:
            rules = dict(self._rules)
        win_s = max(5.0, float(rules.get("window_s", 60.0)))
        cutoff = now - win_s
        recent = [r for r in window_rows if r[0] >= cutoff]

        interactive_totals = sorted(r[3] for r in recent if r[1] == "interactive")
        max_queue = max((r[4] for r in recent), default=0.0)
        n_total = len(recent)
        n_err = sum(1 for r in recent if not r[7])
        err_pct = (100.0 * n_err / n_total) if n_total >= 5 else 0.0
        p95 = _quantile(interactive_totals, 0.95)
        p99 = _quantile(interactive_totals, 0.99)

        conditions: dict[str, dict] = {}

        if rules["interactive_p95_ms"] > 0 and interactive_totals and p95 > rules["interactive_p95_ms"]:
            conditions["slo:interactive_p95"] = {
                "rule": "interactive_p95_ms",
                "severity": "warning",
                "title": "Interactive p95 latency exceeded SLO",
                "detail": f"Observed {p95:.1f} ms > target {rules['interactive_p95_ms']:.0f} ms",
                "value": round(p95, 2),
                "threshold": rules["interactive_p95_ms"],
            }
        if rules["interactive_p99_ms"] > 0 and interactive_totals and p99 > rules["interactive_p99_ms"]:
            conditions["slo:interactive_p99"] = {
                "rule": "interactive_p99_ms",
                "severity": "critical",
                "title": "Interactive p99 latency exceeded SLO",
                "detail": f"Observed {p99:.1f} ms > target {rules['interactive_p99_ms']:.0f} ms",
                "value": round(p99, 2),
                "threshold": rules["interactive_p99_ms"],
            }
        if rules["max_queue_wait_ms"] > 0 and recent and max_queue > rules["max_queue_wait_ms"]:
            conditions["slo:queue_wait"] = {
                "rule": "max_queue_wait_ms",
                "severity": "warning",
                "title": "Queue wait threshold exceeded",
                "detail": f"Peak queue wait {max_queue:.1f} ms > {rules['max_queue_wait_ms']:.0f} ms",
                "value": round(max_queue, 2),
                "threshold": rules["max_queue_wait_ms"],
            }
        if rules["error_rate_pct"] > 0 and n_total >= 5 and err_pct > rules["error_rate_pct"]:
            conditions["slo:error_rate"] = {
                "rule": "error_rate_pct",
                "severity": "critical",
                "title": "Error rate above threshold",
                "detail": f"Error rate {err_pct:.1f}% ({n_err}/{n_total}) > {rules['error_rate_pct']:.1f}%",
                "value": round(err_pct, 2),
                "threshold": rules["error_rate_pct"],
            }
        if rules["backend_utilization_pct"] > 0:
            thresh = rules["backend_utilization_pct"]
            for bid, g in gates.items():
                cap = max(1, int(g.get("capacity") or 1))
                in_flight = int(g.get("in_flight") or 0)
                waiting = int(g.get("waiting") or 0)
                util = min(100.0, 100.0 * (in_flight + waiting) / cap)
                if util >= thresh:
                    conditions[f"backend_util:{bid}"] = {
                        "rule": "backend_utilization_pct",
                        "severity": "warning" if waiting == 0 else "critical",
                        "title": f"Backend gate '{bid}' saturated",
                        "detail": f"{in_flight}/{cap} active, {waiting} queued ({util:.0f}% >= {thresh:.0f}%)",
                        "value": round(util, 1),
                        "threshold": thresh,
                    }
        for up in upstreams:
            name = up.get("name") or up.get("id") or "upstream"
            if rules["upstream_disconnect"] and up.get("status") == "failed":
                conditions[f"upstream_down:{name}"] = {
                    "rule": "upstream_disconnect",
                    "severity": "critical",
                    "title": f"Upstream '{name}' failed / disconnected",
                    "detail": up.get("detail") or "Upstream server unreachable",
                }
            if rules["tool_drift"] and up.get("drift"):
                conditions[f"tool_drift:{name}"] = {
                    "rule": "tool_drift",
                    "severity": "critical",
                    "title": f"Tool-definition drift detected on '{name}'",
                    "detail": up.get("detail") or "Fingerprint mismatch after connect",
                }

        newly_fired: list[dict] = []
        changed = False
        now_r = round(now, 3)
        with self._lock:
            for key, info in conditions.items():
                cur = self._active.get(key)
                if cur is None:
                    alert = {
                        "id": f"alt_{secrets.token_hex(5)}",
                        "key": key,
                        "status": "firing",
                        "first_ts": now_r,
                        "last_ts": now_r,
                        "acknowledged_ts": None,
                        "resolved_ts": None,
                        **info,
                    }
                    self._active[key] = alert
                    newly_fired.append(dict(alert))
                    changed = True
                else:
                    cur["last_ts"] = now_r
                    cur["detail"] = info.get("detail", cur.get("detail"))
                    cur["severity"] = info.get("severity", cur.get("severity"))
                    if "value" in info:
                        cur["value"] = info["value"]

            for key in list(self._active.keys()):
                if key not in conditions:
                    resolved = self._active.pop(key)
                    resolved["status"] = "resolved"
                    resolved["resolved_ts"] = now_r
                    self._history.append(resolved)
                    self._history = self._history[-200:]
                    changed = True

            if changed:
                self._save_locked()

        slo = {
            "compliant": not any(c.get("rule", "").startswith(("interactive_", "max_queue", "error_rate")) for c in conditions.values()),
            "window_s": win_s,
            "samples": n_total,
            "interactive_p95_ms": round(p95, 2),
            "interactive_p99_ms": round(p99, 2),
            "max_queue_wait_ms": round(max_queue, 2),
            "error_rate_pct": round(err_pct, 2),
            "targets": {
                "interactive_p95_ms": rules["interactive_p95_ms"],
                "interactive_p99_ms": rules["interactive_p99_ms"],
                "max_queue_wait_ms": rules["max_queue_wait_ms"],
                "error_rate_pct": rules["error_rate_pct"],
            },
        }
        return slo, newly_fired

    def snapshot(self, *, slo: dict | None = None) -> dict:
        with self._lock:
            active = sorted(self._active.values(), key=lambda a: a.get("last_ts", 0), reverse=True)
            history = list(reversed(self._history[-100:]))
            rules = dict(self._rules)
        return {
            "rules": rules,
            "active": active,
            "history": history,
            "firing_count": sum(1 for a in active if a.get("status") == "firing"),
            "acknowledged_count": sum(1 for a in active if a.get("status") == "acknowledged"),
            "slo": slo,
        }

    async def notify_webhook(self, alerts: list[dict]) -> None:
        if not alerts:
            return
        with self._lock:
            url = str(self._rules.get("webhook_url") or "").strip()
        if not url:
            return
        try:
            await asyncio.to_thread(admin_guard.check_http_upstream, url)
            async with httpx.AsyncClient(timeout=httpx.Timeout(5.0), follow_redirects=False) as client:
                await client.post(url, json={"source": "mcp-qos", "alerts": alerts})
        except Exception:
            pass
