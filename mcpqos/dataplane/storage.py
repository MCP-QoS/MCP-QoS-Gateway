"""
Optional persistent SQLite history store for gateway traces & historical metrics.

Off by default (`MCPQOS_PERSIST=1` or runtime toggle in Settings enables it) so the default
lightweight local in-memory mode and existing tests run without disk writes. Uses Python
stdlib `sqlite3` in WAL mode with bounded retention pruning.
"""
from __future__ import annotations

import os
import sqlite3
import threading
import time

DEFAULT_DB_PATH = os.environ.get(
    "MCPQOS_HISTORY_DB",
    os.path.join(os.path.expanduser("~"), ".mcpqos", "history.db"),
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    agent TEXT,
    identity_verified INTEGER DEFAULT 0,
    tool TEXT NOT NULL,
    tier TEXT NOT NULL,
    backend TEXT NOT NULL,
    upstream TEXT,
    total_ms REAL NOT NULL,
    queue_ms REAL NOT NULL,
    exec_ms REAL NOT NULL,
    server_exec_ms REAL DEFAULT 0.0,
    ok INTEGER NOT NULL,
    status INTEGER NOT NULL,
    error TEXT,
    trace_id TEXT,
    parent_span_id TEXT,
    span_id TEXT,
    session_id TEXT,
    protocol_era TEXT,
    cost_class TEXT,
    effect_class TEXT,
    policy_source TEXT
);
CREATE INDEX IF NOT EXISTS idx_calls_ts ON calls(ts DESC);
"""


class HistoryStore:
    """Thread-safe SQLite store for call traces and time-bucketed metrics."""

    def __init__(self, db_path: str | None = None, enabled: bool | None = None, retention_hours: float = 168.0):
        self._path = db_path or os.environ.get("MCPQOS_HISTORY_DB", DEFAULT_DB_PATH)
        self._enabled = (os.environ.get("MCPQOS_PERSIST", "0") == "1") if enabled is None else bool(enabled)
        self._retention_hours = max(1.0, float(os.environ.get("MCPQOS_RETENTION_HOURS", str(retention_hours))))
        self._lock = threading.Lock()
        self._conn: sqlite3.Connection | None = None
        self._last_prune: float = 0.0
        if self._enabled:
            self._open()

    @property
    def enabled(self) -> bool:
        with self._lock:
            return self._enabled

    @property
    def retention_hours(self) -> float:
        with self._lock:
            return self._retention_hours

    def _open(self) -> None:
        os.makedirs(os.path.dirname(self._path) or ".", exist_ok=True)
        conn = sqlite3.connect(self._path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.executescript(_SCHEMA)
        conn.commit()
        self._conn = conn

    def configure(self, *, enabled: bool | None = None, retention_hours: float | None = None) -> dict:
        with self._lock:
            if enabled is not None:
                self._enabled = bool(enabled)
                if self._enabled and self._conn is None:
                    self._open()
                elif not self._enabled and self._conn is not None:
                    self._conn.close()
                    self._conn = None
            if retention_hours is not None:
                self._retention_hours = max(1.0, float(retention_hours))
            return self.status_locked()

    def status_locked(self) -> dict:
        count = 0
        if self._conn is not None:
            row = self._conn.execute("SELECT COUNT(*) AS n FROM calls").fetchone()
            count = int(row["n"]) if row else 0
        return {
            "enabled": self._enabled,
            "db_path": self._path if self._enabled else None,
            "retention_hours": self._retention_hours,
            "stored_calls": count,
        }

    def status(self) -> dict:
        with self._lock:
            return self.status_locked()

    def record_call(self, call: dict) -> None:
        with self._lock:
            if not self._enabled or self._conn is None:
                return
            self._conn.execute(
                """
                INSERT INTO calls (
                    ts, agent, identity_verified, tool, tier, backend, upstream,
                    total_ms, queue_ms, exec_ms, server_exec_ms, ok, status, error,
                    trace_id, parent_span_id, span_id, session_id, protocol_era,
                    cost_class, effect_class, policy_source
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    float(call.get("ts") or time.time()),
                    call.get("agent"),
                    1 if call.get("identity_verified") else 0,
                    str(call.get("tool") or ""),
                    str(call.get("tier") or "interactive"),
                    str(call.get("backend") or "unknown"),
                    call.get("upstream"),
                    float(call.get("total_ms") or 0.0),
                    float(call.get("queue_ms") or 0.0),
                    float(call.get("exec_ms") or 0.0),
                    float(call.get("server_exec_ms") or 0.0),
                    1 if call.get("ok") else 0,
                    int(call.get("status") or 200),
                    call.get("error"),
                    call.get("trace_id"),
                    call.get("parent_span_id"),
                    call.get("span_id"),
                    call.get("session_id"),
                    call.get("protocol_era"),
                    call.get("cost_class"),
                    call.get("effect_class"),
                    call.get("policy_source"),
                ),
            )
            now = time.time()
            if now - self._last_prune >= 300.0:
                cutoff = now - self._retention_hours * 3600.0
                self._conn.execute("DELETE FROM calls WHERE ts < ?", (cutoff,))
                self._last_prune = now
            self._conn.commit()

    def load_recent(self, limit: int = 2000, since: float = 0.0) -> list[dict]:
        with self._lock:
            if not self._enabled or self._conn is None:
                return []
            rows = self._conn.execute(
                "SELECT * FROM calls WHERE ts > ? ORDER BY ts DESC LIMIT ?",
                (since, max(1, min(limit, 5000))),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d.pop("id", None)
                d["ok"] = bool(d["ok"])
                d["identity_verified"] = bool(d["identity_verified"])
                out.append(d)
            return out

    def query_buckets(self, since: float, bucket_s: float = 60.0) -> list[dict]:
        with self._lock:
            if not self._enabled or self._conn is None:
                return []
            b = max(5.0, float(bucket_s))
            rows = self._conn.execute(
                """
                SELECT
                    CAST(ts / ? AS INTEGER) * ? AS bucket_ts,
                    COUNT(*) AS n,
                    SUM(CASE WHEN ok = 1 THEN 1 ELSE 0 END) AS ok_n,
                    AVG(total_ms) AS mean_ms,
                    MAX(total_ms) AS max_ms,
                    AVG(queue_ms) AS mean_queue_ms,
                    AVG(exec_ms) AS mean_exec_ms
                FROM calls
                WHERE ts >= ?
                GROUP BY CAST(ts / ? AS INTEGER)
                ORDER BY bucket_ts ASC
                """,
                (b, b, since, b),
            ).fetchall()
            return [
                {
                    "ts": round(float(r["bucket_ts"]), 3),
                    "n": int(r["n"]),
                    "rate_rps": round(float(r["n"]) / b, 3),
                    "ok_frac": round(float(r["ok_n"]) / float(r["n"]), 4) if r["n"] else 1.0,
                    "mean_ms": round(float(r["mean_ms"] or 0.0), 3),
                    "max_ms": round(float(r["max_ms"] or 0.0), 3),
                    "mean_queue_ms": round(float(r["mean_queue_ms"] or 0.0), 3),
                    "mean_exec_ms": round(float(r["mean_exec_ms"] or 0.0), 3),
                }
                for r in rows
            ]

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None
