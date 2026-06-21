"""
Gate G0 smoke test: stateless round-trip through the proxy + trace verification.

Starts the reference MCP server and the MCP-QoS proxy as subprocesses, waits for health,
sends one JSON-RPC tools/call through the proxy, asserts a valid result and that the
decomposer wrote a trace row, then tears everything down. Exit 0 on success.

    python scripts/smoke_test.py
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from urllib.request import Request, urlopen

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRACE = os.path.join(ROOT, "results", "smoke_trace.jsonl")


def _wait_health(url: str, timeout: float = 15.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urlopen(url, timeout=1.0) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.3)
    return False


def _post(url: str, body: dict) -> dict:
    req = Request(url, data=json.dumps(body).encode(), method="POST",
                  headers={"content-type": "application/json", "X-Agent-Tier": "interactive"})
    with urlopen(req, timeout=10.0) as r:
        return json.loads(r.read().decode())


def main() -> int:
    env = dict(os.environ)
    env["MCP_TRACE_PATH"] = TRACE
    env["MCP_SERVER_URL"] = "http://127.0.0.1:8001/mcp"
    env["PYTHONPATH"] = ROOT
    if os.path.exists(TRACE):
        os.remove(TRACE)

    py = sys.executable
    server = subprocess.Popen(
        [py, "-m", "uvicorn", "mcp_servers.reference_server:app", "--host", "127.0.0.1", "--port", "8001"],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    proxy = subprocess.Popen(
        [py, "-m", "uvicorn", "dataplane.proxy:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    rc = 1
    try:
        assert _wait_health("http://127.0.0.1:8001/healthz"), "server did not become healthy"
        assert _wait_health("http://127.0.0.1:8000/healthz"), "proxy did not become healthy"
        print("[ok] server + proxy healthy (stateless, no Mcp-Session-Id)")

        body = {"jsonrpc": "2.0", "id": "smoke-1", "method": "tools/call",
                "params": {"name": "db_query_simple", "arguments": {"q": "select 1"}}}
        resp = _post("http://127.0.0.1:8000/mcp", body)
        assert resp.get("id") == "smoke-1", f"bad id: {resp}"
        assert resp.get("result", {}).get("ok") is True, f"bad result: {resp}"
        print(f"[ok] round-trip via proxy: tool={resp['result']['tool']} "
              f"server_exec_ms={resp['result']['server_exec_ms']}")

        time.sleep(0.3)  # let the trace flush
        assert os.path.exists(TRACE), "no trace file written"
        with open(TRACE) as fh:
            lines = [l for l in fh if l.strip()]
        assert lines, "trace file empty"
        sample = json.loads(lines[-1])
        for key in ("serialize_ms", "queue_ms", "exec_ms", "total_ms", "proxy_overhead_ms"):
            assert key in sample, f"trace missing {key}"
        print(f"[ok] decomposer wrote trace: total_ms={sample['total_ms']} "
              f"proxy_overhead_ms={sample['proxy_overhead_ms']} tier={sample['tier']}")
        print("\nGATE G0 PASSED — stateless round-trip + decomposition works.")
        rc = 0
    except AssertionError as e:
        print(f"\nGATE G0 FAILED: {e}")
    finally:
        for p in (proxy, server):
            p.send_signal(signal.SIGTERM)
        for p in (proxy, server):
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
    return rc


if __name__ == "__main__":
    sys.exit(main())
