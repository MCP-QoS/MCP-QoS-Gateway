"""Starts and stops the pilot's own stack: a throwaway Postgres cluster, the API stub, the
reference MCP server and the MCP-QoS proxy, all on dedicated ports (config.PORTS) so nothing
collides with other local servers.

The proxy runs with QoS enforcement OFF (pass-through FIFO). The pilot measures how LLM agents
react to backend congestion; WFQ would shield their interactive calls from exactly that
congestion. This is an operating point (docs/17 §8), recorded in each run's meta.
"""
from __future__ import annotations

import contextlib
import getpass
import os
import shutil
import subprocess
import sys
import time

import httpx

from experiments.pilot import config

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PGBIN = os.environ.get("PGBIN", "/Library/PostgreSQL/18/bin")
PGDATA = os.path.join(ROOT, ".localpg-pilot")
LOGDIR = os.environ.get("PILOT_LOGDIR", "/tmp/mcpqos_pilot")


def _wait_http(url: str, timeout: float = 20.0) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        try:
            r = httpx.get(url, timeout=1.0)
            if r.status_code == 200:
                return r.json()
        except httpx.HTTPError:
            pass
        time.sleep(0.25)
    raise RuntimeError(f"{url} did not come up")


def _pg(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([os.path.join(PGBIN, args[0]), *args[1:]], capture_output=True, text=True)


def start_postgres() -> str:
    port = str(config.PORTS["pg"])
    if not os.path.isdir(PGDATA):
        r = _pg("initdb", "-A", "trust", "-U", getpass.getuser(), "-D", PGDATA)
        if r.returncode:
            raise RuntimeError(r.stderr)
    _pg("pg_ctl", "-D", PGDATA, "-l", os.path.join(PGDATA, "server.log"),
        "-o", f"-p {port} -k /tmp -c listen_addresses=127.0.0.1", "-w", "start")
    for _ in range(60):
        if _pg("pg_isready", "-h", "127.0.0.1", "-p", port).returncode == 0:
            break
        time.sleep(0.5)
    _pg("createdb", "-h", "127.0.0.1", "-p", port, "mcpqos")
    r = _pg("psql", "-q", "-h", "127.0.0.1", "-p", port, "-d", "mcpqos",
            "-f", os.path.join(ROOT, "backends", "postgres", "schema.sql"))
    if r.returncode:
        raise RuntimeError(r.stderr)
    return f"postgresql://{getpass.getuser()}@127.0.0.1:{port}/mcpqos"


def stop_postgres(remove: bool = True) -> None:
    _pg("pg_ctl", "-D", PGDATA, "stop", "-m", "fast")
    if remove:
        shutil.rmtree(PGDATA, ignore_errors=True)


class Stack:
    """`with Stack(...) as s:` — the full pilot stack; torn down on exit."""

    def __init__(self, name: str, pg_pool: int = 8, api_concurrency: int = 8,
                 api_base_ms: float = 80.0, api_jitter_ms: float = 20.0,
                 db_complex_factor: int = 8) -> None:
        self.name = name
        self.settings = {"pg_pool": pg_pool, "api_concurrency": api_concurrency,
                         "api_base_ms": api_base_ms, "api_jitter_ms": api_jitter_ms,
                         "db_complex_factor": db_complex_factor, "qos_enabled": False}
        self._procs: list[subprocess.Popen] = []
        self.proxy = f"http://127.0.0.1:{config.PORTS['proxy']}"

    def _spawn(self, label: str, module: str, port: int, env: dict) -> None:
        os.makedirs(LOGDIR, exist_ok=True)
        log = open(os.path.join(LOGDIR, f"{label}.log"), "w")
        self._procs.append(subprocess.Popen(
            [sys.executable, "-m", "uvicorn", module, "--host", "127.0.0.1", "--port", str(port),
             "--log-level", "warning"],
            cwd=ROOT, env={**os.environ, "PYTHONPATH": ROOT, **env}, stdout=log, stderr=log))

    def __enter__(self) -> "Stack":
        s, p = self.settings, config.PORTS
        try:
            dsn = start_postgres()
            self._spawn("api", "backends.api_stub.server:app", p["api"],
                        {"API_CONCURRENCY": str(s["api_concurrency"]), "API_BASE_MS": str(s["api_base_ms"]),
                         "API_JITTER_MS": str(s["api_jitter_ms"]), "API_QUEUE_MAX": "100000"})
            self._spawn("server", "mcp_servers.reference_server:app", p["server"],
                        {"DATABASE_URL": dsn, "PG_POOL_MAX": str(s["pg_pool"]),
                         "DB_COMPLEX_FACTOR": str(s["db_complex_factor"]),
                         "API_STUB_URL": f"http://127.0.0.1:{p['api']}/call"})
            os.makedirs(os.path.join(ROOT, "results", "pilot"), exist_ok=True)
            self._spawn("proxy", "dataplane.proxy:app", p["proxy"],
                        {"QOS_ENABLED": "0", "MCP_SERVER_URL": f"http://127.0.0.1:{p['server']}/mcp",
                         "MCP_TRACE_PATH": os.path.join(ROOT, "results", "pilot", f"trace_{self.name}.jsonl"),
                         "MCPQOS_SESSIONS_PATH": os.path.join(LOGDIR, "sessions.json"),
                         "MCPQOS_TASKS": "off"})
            health = _wait_http(f"http://127.0.0.1:{p['server']}/healthz")
            if not health.get("backends", {}).get("postgres", health.get("postgres")):
                raise RuntimeError(f"reference server not connected to Postgres: {health}")
            ph = _wait_http(f"{self.proxy}/healthz")
            if "qos_enabled" not in ph:
                raise RuntimeError(f"port {p['proxy']} is not the MCP-QoS proxy: {ph}")
        except Exception:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *exc) -> None:
        for proc in reversed(self._procs):
            with contextlib.suppress(Exception):
                proc.terminate()
                proc.wait(5)
        self._procs.clear()
        stop_postgres(remove=True)
