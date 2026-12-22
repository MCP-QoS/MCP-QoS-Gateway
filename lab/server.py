"""
MCP-QoS Research Laboratory — backend.

One process that turns the repo into a control center: it orchestrates the stack
(API stub → reference server → proxy → QPC controller → load generators), streams live
telemetry over a WebSocket, forwards control actions (QoS toggle, weights, caps,
failure injection), launches the gate experiments (E1/E7/E8/E9) with streamed console
output, and lists saved results. The frontend (lab/static/) is a self-contained
vanilla-JS single page — no build step, no npm, in keeping with the repo's
dependency-light philosophy.

Run:
    make lab            # uvicorn lab.server:app on :8100, then open http://127.0.0.1:8100

Everything the lab starts is a child process of this server and is torn down with it.
The lab talks to the same HTTP surfaces the experiments use (`/control/state`,
`/control/config`, `/admin/concurrency`), so what you see is what the controller sees.
"""
from __future__ import annotations

import asyncio
import glob
import json
import os
import signal
import subprocess
import sys
import time
from contextlib import asynccontextmanager

import httpx
from fastapi import APIRouter, FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from dataplane.admin_guard import LocalOnlyMiddleware, admin_headers, stdio_command

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable

PROXY_PORT = int(os.environ.get("LAB_PROXY_PORT", "8010"))
SERVER_PORT = 8001
STUB_PORT = 8002
PROXY = f"http://127.0.0.1:{PROXY_PORT}"
SERVER = f"http://127.0.0.1:{SERVER_PORT}"
STUB = f"http://127.0.0.1:{STUB_PORT}"

# ---------------------------------------------------------------------------
# Child-process registry: everything the lab starts dies with the lab.
# ---------------------------------------------------------------------------

_procs: dict[str, subprocess.Popen] = {}


def _alive(name: str) -> bool:
    p = _procs.get(name)
    return p is not None and p.poll() is None


def _spawn(name: str, cmd: list[str], env: dict | None = None) -> None:
    _kill(name)
    full_env = {**os.environ, "PYTHONPATH": ROOT, **(env or {})}
    _procs[name] = subprocess.Popen(cmd, cwd=ROOT, env=full_env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _kill(name: str) -> None:
    p = _procs.pop(name, None)
    if p is not None and p.poll() is None:
        p.terminate()
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired:
            p.kill()


def _kill_all() -> None:
    for name in list(_procs):
        _kill(name)


# ---------------------------------------------------------------------------
# Telemetry poller -> WebSocket broadcast
# ---------------------------------------------------------------------------

_ws_clients: set[WebSocket] = set()
_last_frame: dict = {}


async def _poll_telemetry() -> None:
    """Poll the proxy + stub at 2 Hz and broadcast one JSON frame to every client."""
    async with httpx.AsyncClient(headers=admin_headers(), timeout=httpx.Timeout(2.0)) as client:
        while True:
            frame: dict = {"ts": round(time.time(), 3),
                           "stack": {n: _alive(n) for n in
                                     ("stub", "server", "proxy", "controller", "load")}}
            try:
                r = await client.get(f"{PROXY}/control/state", params={"window_s": 2.0})
                frame["state"] = r.json()
            except Exception:  # noqa: BLE001 -- proxy down is a valid lab state
                frame["state"] = None
            try:
                r = await client.get(f"{STUB}/healthz")
                frame["stub"] = r.json()
            except Exception:  # noqa: BLE001
                frame["stub"] = None
            try:
                r = await client.get(f"{SERVER}/healthz")
                frame["server"] = r.json()
            except Exception:  # noqa: BLE001
                frame["server"] = None
            # Latest controller decision (if the controller is running).
            frame["controller"] = _tail_jsonl("results/scratch/qpc_lab.jsonl")

            global _last_frame
            _last_frame = frame
            dead = []
            for ws in _ws_clients:
                try:
                    await ws.send_json(frame)
                except Exception:  # noqa: BLE001
                    dead.append(ws)
            for ws in dead:
                _ws_clients.discard(ws)
            await asyncio.sleep(0.5)


def _tail_jsonl(rel_path: str) -> dict | None:
    path = os.path.join(ROOT, rel_path)
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - 8192))
            lines = fh.read().decode(errors="replace").strip().splitlines()
        for line in reversed(lines):
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue
    except OSError:
        return None
    return None


# ---------------------------------------------------------------------------
# Explicit application & feature boundaries: product-facing vs research-only
# ---------------------------------------------------------------------------

product_router = APIRouter(tags=["product"])
research_router = APIRouter(tags=["research"])

PRODUCT_ROUTES = (
    "/api/version",
    "/api/boundaries",
    "/api/control/config",
    "/api/trust/state",
    "/api/scan",
    "/api/gateway/upstreams",
    "/api/gateway/connect",
    "/api/gateway/disconnect",
    "/api/gateway/rescan",
    "/api/gateway/sessions",
    "/api/gateway/assignments",
    "/api/gateway/assignments/config",
    "/api/agents/discover",
    "/api/mcp/servers",
    "/api/mcp/connect",
    "/api/mcp/disconnect",
)

RESEARCH_ROUTES = (
    "/ws/telemetry",
    "/api/stack/start",
    "/api/stack/stop",
    "/api/load/start",
    "/api/load/stop",
    "/api/controller/start",
    "/api/controller/stop",
    "/api/inject/capacity",
    "/ws/experiment/{name}",
    "/api/traces",
    "/api/results",
    "/api/figures",
)


@research_router.websocket("/ws/telemetry")
async def ws_telemetry(ws: WebSocket) -> None:
    await ws.accept()
    _ws_clients.add(ws)
    try:
        if _last_frame:
            await ws.send_json(_last_frame)
        while True:
            await ws.receive_text()      # keepalive/no-op; broadcast happens in the poller
    except WebSocketDisconnect:
        _ws_clients.discard(ws)


# --- stack orchestration ----------------------------------------------------

@research_router.post("/api/stack/start")
async def stack_start(request: Request) -> dict:
    """Start stub + server + proxy (simulated-latency backends by default: zero deps).
    Body: {"qos": bool, "api_concurrency": int}"""
    body = await request.json() if int(request.headers.get("content-length") or 0) else {}
    qos = bool(body.get("qos", True))
    api_c = int(body.get("api_concurrency", 8))

    _spawn("stub", [PY, "-m", "uvicorn", "backends.api_stub.server:app",
                    "--host", "127.0.0.1", "--port", str(STUB_PORT)],
           env={"API_CONCURRENCY": str(api_c), "API_QUEUE_MAX": "512"})
    _spawn("server", [PY, "-m", "uvicorn", "mcp_servers.reference_server:app",
                      "--host", "127.0.0.1", "--port", str(SERVER_PORT)],
           env={"API_STUB_URL": f"{STUB}/call"})
    _spawn("proxy", [PY, "-m", "uvicorn", "dataplane.proxy:app",
                     "--host", "127.0.0.1", "--port", str(PROXY_PORT)],
           env={"QOS_ENABLED": "1" if qos else "0",
                "MCP_TRACE_PATH": "results/scratch/trace_lab.jsonl",
                "MCP_SERVER_URL": f"{SERVER}/mcp"})
    return {"started": True}


@research_router.post("/api/stack/stop")
async def stack_stop() -> dict:
    _kill_all()
    return {"stopped": True}


# --- load generation ----------------------------------------------------------

@research_router.post("/api/load/start")
async def load_start(request: Request) -> dict:
    """Mixed-tier closed-loop load. Body: {interactive, batch, background} plus optional
    experiment knobs {duration, seed, pattern in steady|ramp|burst}."""
    body = await request.json()
    cmd = [PY, "-m", "lab.loadgen",
           "--interactive", str(int(body.get("interactive", 4))),
           "--batch", str(int(body.get("batch", 12))),
           "--background", str(int(body.get("background", 12))),
           "--target", f"{PROXY}/mcp"]
    pattern = str(body.get("pattern", "steady"))
    if pattern in ("steady", "ramp", "burst"):
        cmd += ["--pattern", pattern]
    if body.get("duration"):
        cmd += ["--duration", str(float(body["duration"]))]
    if body.get("seed") is not None:
        cmd += ["--seed", str(int(body["seed"]))]
    _spawn("load", cmd)
    return {"started": True, "pattern": pattern, "duration": body.get("duration") or 0,
            "seed": body.get("seed")}


@research_router.post("/api/load/stop")
async def load_stop() -> dict:
    _kill("load")
    return {"stopped": True}


# --- controller ---------------------------------------------------------------

@research_router.post("/api/controller/start")
async def controller_start() -> dict:
    try:
        os.remove(os.path.join(ROOT, "results", "qpc_lab.jsonl"))
    except OSError:
        pass
    _spawn("controller", [PY, "-m", "control.qpc_controller", "--proxy", PROXY,
                          "--interval", "1.0", "--dwell", "3",
                          "--log", "results/scratch/qpc_lab.jsonl"])
    return {"started": True}


@research_router.post("/api/controller/stop")
async def controller_stop() -> dict:
    _kill("controller")
    return {"stopped": True}


# --- control actions & failure injection --------------------------------------

@product_router.post("/api/control/config")
async def control_config(request: Request) -> JSONResponse:
    """Forward {qos_enabled, weights, caps} to the proxy."""
    body = await request.json()
    async with httpx.AsyncClient(headers=admin_headers(), timeout=httpx.Timeout(3.0)) as c:
        r = await c.post(f"{PROXY}/control/config", json=body)
        return JSONResponse(r.json(), status_code=r.status_code)


@research_router.post("/api/inject/capacity")
async def inject_capacity(request: Request) -> JSONResponse:
    """The capacity-shift injector: resize the API stub's concurrency live."""
    body = await request.json()
    async with httpx.AsyncClient(headers=admin_headers(), timeout=httpx.Timeout(3.0)) as c:
        r = await c.post(f"{STUB}/admin/concurrency", json={"value": int(body["value"])})
        return JSONResponse(r.json(), status_code=r.status_code)


# --- experiments ---------------------------------------------------------------

EXPERIMENTS = {
    "e8-engine": [PY, "-m", "experiments.e8_sim_validation", "--mode", "engine"],
    "sim-sweeps": [PY, "-m", "simulator.sweeps", "all"],
    "e6-model": ["bash", "scripts/validate_model.sh"],
    "e7-placement": ["bash", "scripts/run_e7.sh"],
    "e8-testbed": ["bash", "scripts/validate_sim.sh"],
    "e9-shift": ["bash", "scripts/run_e9.sh"],
}

_exp_proc: subprocess.Popen | None = None


@research_router.websocket("/ws/experiment/{name}")
async def ws_experiment(ws: WebSocket, name: str) -> None:
    """Run one experiment, streaming stdout lines to the client. One at a time."""
    global _exp_proc
    await ws.accept()
    if name not in EXPERIMENTS:
        await ws.send_text(f"unknown experiment: {name}")
        await ws.close()
        return
    if _exp_proc is not None and _exp_proc.poll() is None:
        await ws.send_text("another experiment is already running")
        await ws.close()
        return
    # Experiments own the shared ports: stop any lab-started stack first.
    _kill_all()
    proc = subprocess.Popen(EXPERIMENTS[name], cwd=ROOT,
                            env={**os.environ, "PYTHONPATH": ROOT},
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, bufsize=1, start_new_session=True)
    _exp_proc = proc
    loop = asyncio.get_event_loop()
    try:
        while True:
            line = await loop.run_in_executor(None, proc.stdout.readline)
            if not line:
                break
            await ws.send_text(line.rstrip("\n"))
        rc = proc.wait()
        await ws.send_text(f"[experiment {name} finished, exit {rc}]")
    except WebSocketDisconnect:
        # Client went away: kill the whole process group (the drivers spawn children).
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except OSError:
            pass
    finally:
        if proc.poll() is None:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            except OSError:
                pass
        try:
            await ws.close()
        except Exception:  # noqa: BLE001
            pass


@research_router.get("/api/traces")
async def traces(n: int = 60) -> dict:
    """Tail of the proxy's per-request latency decomposition (CN5) — drives the trace
    waterfall (serialize / queue / exec / parse / overhead per request)."""
    path = os.path.join(ROOT, "results", "trace_lab.jsonl")
    out: list[dict] = []
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - 200_000))
            lines = fh.read().decode(errors="replace").splitlines()
        for line in lines[-n:]:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    except OSError:
        pass
    return {"traces": out}


@product_router.get("/api/version")
async def version() -> dict:
    """The package version, so the UI never shows a hard-coded one."""
    from mcpqos import __version__
    return {"version": __version__}


@product_router.get("/api/boundaries")
async def boundaries(request: Request) -> dict:
    """Explicit product vs. research route boundaries and active feature state."""
    return {
        "research_enabled": bool(getattr(request.app.state, "research_enabled", True)),
        "product_routes": list(PRODUCT_ROUTES),
        "research_routes": list(RESEARCH_ROUTES),
    }


@research_router.get("/api/results")
async def results() -> dict:
    """Saved experiment metadata, newest first (the research-notebook view)."""
    out = []
    for path in sorted(glob.glob(os.path.join(ROOT, "results", "e*", "*.meta.json")),
                       key=os.path.getmtime, reverse=True):
        try:
            meta = json.load(open(path))
            out.append({"file": os.path.basename(path),
                        "mtime": os.path.getmtime(path), "meta": meta})
        except (OSError, json.JSONDecodeError):
            continue
    return {"results": out}


@research_router.get("/api/figures")
async def figures() -> dict:
    """Generated publication figures + the evaluation stats table (the paper artifacts).

    Figures/tables are produced by `make paper` (analysis/figures.py + analysis/report.py)
    and served statically under /paper/figures; this lists them for the Results page.
    """
    fdir = os.path.join(ROOT, "results", "figures")
    figs = []
    for path in sorted(glob.glob(os.path.join(fdir, "*.png"))):
        name = os.path.basename(path)[:-4]
        figs.append({
            "name": name,
            # Served by the StaticFiles mount below (/paper/figures), which the Vite dev server
            # also proxies. The old /results/figures/ URLs matched no route (broken previews).
            "png": f"/paper/figures/{name}.png",
            "pdf": f"/paper/figures/{name}.pdf" if os.path.exists(os.path.join(fdir, name + ".pdf")) else None,
            "mtime": os.path.getmtime(path),
        })
    stats_path = os.path.join(ROOT, "results", "tables", "evaluation.md")
    stats_md = open(stats_path).read() if os.path.exists(stats_path) else ""
    return {"figures": figs, "stats_md": stats_md}


# --- trust / security surface (the MCP-QoS trust layer) ----------------------
# The proxy already scans every tools/list and risk-gates every tools/call (see
# trust/gate.py); these routes expose that to the Security page. Nothing here fabricates
# data: /api/trust/state proxies the live proxy log, /api/scan runs the real scanner.

# In-memory registry of servers the operator has scanned/guarded from the UI. This mirrors
# what `mcpqos scan` pins to disk, but scoped to the lab session so the Security page has a
# list to render. Live fronting/routing of these servers is done by the proxy at /mcp.
_MCP_SERVERS: list[dict] = []


@product_router.get("/api/trust/state")
async def trust_state(limit: int = 100) -> dict:
    """Live trust decisions from the proxy (scan summaries + risk-gated calls). Degrades to a
    clear 'proxy offline' shape if the stack isn't running, so the UI never shows fake data."""
    try:
        async with httpx.AsyncClient(headers=admin_headers(), timeout=httpx.Timeout(2.0)) as client:
            r = await client.get(f"{PROXY}/trust/state", params={"limit": limit})
            return r.json()
    except Exception:  # noqa: BLE001 -- proxy not up yet
        return {"trust_enabled": False, "mode": "offline", "n": 0,
                "blocked": 0, "reviewed": 0, "recent": [], "proxy_online": False}


def _stdio_refusal(source: str, target: str) -> JSONResponse | None:
    """Scanning a stdio server starts its program: apply the gateway's program allowlist."""
    if source != "stdio":
        return None
    try:
        stdio_command(target)
    except (PermissionError, ValueError) as e:
        return JSONResponse({"error": str(e), "source": source, "target": target},
                            status_code=403)
    return None


@product_router.post("/api/scan")
async def scan_server(request: Request) -> JSONResponse:
    """Run the real trust scanner against an MCP server and return its A–F Scorecard.

    Body: {source: "http"|"stdio"|"file", target: str, name?: str, pin?: bool}
    The scanner completes the MCP handshake, pulls tools/list, and runs the poisoning +
    annotation-honesty + rug-pull pipeline. No tool is ever executed (read-only recon)."""
    body = await request.json()
    source = (body.get("source") or "http").strip()
    target = (body.get("target") or "").strip()
    name = body.get("name") or None
    pin = bool(body.get("pin", True))
    if not target:
        return JSONResponse({"error": "target is required"}, status_code=400)
    refused = _stdio_refusal(source, target)
    if refused is not None:
        return refused
    try:
        from trust.scanner import scan
        # scan() uses asyncio.run() internally, so it must run off the event loop.
        card = await asyncio.to_thread(scan, source, target, name=name, pin=pin)
        return JSONResponse(card.as_dict())
    except Exception as e:  # noqa: BLE001 -- surface scan failures to the UI verbatim
        return JSONResponse({"error": f"{type(e).__name__}: {e}",
                             "source": source, "target": target}, status_code=502)


@product_router.get("/api/gateway/upstreams")
async def gateway_upstreams() -> dict:
    """Live upstreams the proxy is fronting (the real multi-server gateway view)."""
    try:
        async with httpx.AsyncClient(headers=admin_headers(), timeout=httpx.Timeout(3.0)) as client:
            return (await client.get(f"{PROXY}/control/upstreams")).json()
    except Exception:  # noqa: BLE001
        return {"upstreams": [], "legacy_target": None, "proxy_online": False}


@product_router.post("/api/gateway/connect")
async def gateway_connect(request: Request) -> JSONResponse:
    """Connect a real MCP server through the proxy: handshake + connect-time trust scan +
    register. Body: {name?, transport: 'http'|'stdio', target}."""
    body = await request.json()
    try:
        async with httpx.AsyncClient(headers=admin_headers(), timeout=httpx.Timeout(60.0)) as client:
            r = await client.post(f"{PROXY}/control/upstreams", json=body)
            return JSONResponse(r.json(), status_code=r.status_code)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": f"proxy unreachable: {e}"}, status_code=502)


@product_router.post("/api/gateway/disconnect")
async def gateway_disconnect(request: Request) -> JSONResponse:
    body = await request.json()
    try:
        async with httpx.AsyncClient(headers=admin_headers(), timeout=httpx.Timeout(5.0)) as client:
            r = await client.post(f"{PROXY}/control/upstreams/disconnect", json=body)
            return JSONResponse(r.json(), status_code=r.status_code)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": f"proxy unreachable: {e}"}, status_code=502)


@product_router.post("/api/gateway/rescan")
async def gateway_rescan() -> JSONResponse:
    """Trigger an immediate rug-pull re-scan of every registered upstream on the proxy."""
    try:
        async with httpx.AsyncClient(headers=admin_headers(), timeout=httpx.Timeout(30.0)) as client:
            r = await client.post(f"{PROXY}/control/rescan")
            return JSONResponse(r.json(), status_code=r.status_code)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": f"proxy unreachable: {e}"}, status_code=502)


@product_router.get("/api/gateway/sessions")
async def gateway_sessions() -> dict:
    """Recent agent connections (MCP initialize handshakes) seen by the proxy."""
    try:
        async with httpx.AsyncClient(headers=admin_headers(), timeout=httpx.Timeout(3.0)) as client:
            return (await client.get(f"{PROXY}/control/sessions")).json()
    except Exception:  # noqa: BLE001
        return {"n": 0, "recent": [], "proxy_online": False}


@product_router.get("/api/gateway/assignments")
async def gateway_assignments() -> dict:
    """The agent→tool tier-binding table + the live agent/tool universe for the matrix UI."""
    try:
        async with httpx.AsyncClient(headers=admin_headers(), timeout=httpx.Timeout(3.0)) as client:
            return (await client.get(f"{PROXY}/control/assignments")).json()
    except Exception:  # noqa: BLE001
        return {"enforce": False, "bindings": {}, "agent_defaults": {},
                "agents": [], "tools": [], "servers": [], "proxy_online": False}


@product_router.post("/api/gateway/assignments")
async def gateway_set_assignment(request: Request) -> JSONResponse:
    """Upsert/clear one agent→tool tier binding on the proxy."""
    body = await request.json()
    try:
        async with httpx.AsyncClient(headers=admin_headers(), timeout=httpx.Timeout(3.0)) as client:
            r = await client.post(f"{PROXY}/control/assignments", json=body)
            return JSONResponse(r.json(), status_code=r.status_code)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": f"proxy unreachable: {e}"}, status_code=502)


@product_router.post("/api/gateway/assignments/config")
async def gateway_assignment_config(request: Request) -> JSONResponse:
    """Set assignment enforce/agent-default config on the proxy."""
    body = await request.json()
    try:
        async with httpx.AsyncClient(headers=admin_headers(), timeout=httpx.Timeout(3.0)) as client:
            r = await client.post(f"{PROXY}/control/assignments/config", json=body)
            return JSONResponse(r.json(), status_code=r.status_code)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": f"proxy unreachable: {e}"}, status_code=502)


@product_router.get("/api/agents/discover")
async def agents_discover(include_empty: bool = False) -> dict:
    """Discover AI agents installed on this machine and the MCP servers they're configured to
    trust (read-only parse of their config files)."""
    try:
        from trust.discovery import discover_agents
        return {"agents": await asyncio.to_thread(discover_agents, include_empty)}
    except Exception as e:  # noqa: BLE001
        return {"agents": [], "error": f"{type(e).__name__}: {e}"}


@product_router.get("/api/mcp/servers")
async def mcp_servers() -> dict:
    """Servers the operator has guarded/scanned from the Security page this session."""
    return {"servers": _MCP_SERVERS}


@product_router.post("/api/mcp/connect")
async def mcp_connect(request: Request) -> JSONResponse:
    """Register + scan an MCP server so it shows up as a guarded server with a live grade.

    Body: {source, target, name?}. Scanning pins the tool definitions (rug-pull baseline),
    so a later re-scan detects silent tool changes."""
    body = await request.json()
    source = (body.get("source") or "http").strip()
    target = (body.get("target") or "").strip()
    name = (body.get("name") or target).strip()
    if not target:
        return JSONResponse({"error": "target is required"}, status_code=400)
    refused = _stdio_refusal(source, target)
    if refused is not None:
        return refused
    try:
        from trust.scanner import scan
        card = await asyncio.to_thread(scan, source, target, name=name, pin=True)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": f"{type(e).__name__}: {e}"}, status_code=502)
    d = card.as_dict()
    entry = {"name": name, "source": source, "target": target,
             "grade": d["grade"], "score": d["score"], "n_tools": d["n_tools"],
             "transport": d["transport"], "summary": d["summary"],
             "n_findings": len(d["findings"]), "added_ts": round(time.time(), 3)}
    # replace any existing entry with the same name (re-scan updates in place)
    _MCP_SERVERS[:] = [s for s in _MCP_SERVERS if s["name"] != name] + [entry]
    return JSONResponse({"connected": entry, "scorecard": d})


@product_router.post("/api/mcp/disconnect")
async def mcp_disconnect(request: Request) -> dict:
    body = await request.json()
    name = (body.get("name") or "").strip()
    _MCP_SERVERS[:] = [s for s in _MCP_SERVERS if s["name"] != name]
    return {"servers": _MCP_SERVERS}


# --- app factory with explicit product/research feature boundaries ----------
PAPER_DIR = os.path.join(ROOT, "results", "figures")
WEB_DIST = os.path.join(ROOT, "lab", "web", "dist")


async def spa(full_path: str):
    """Serve the built SPA (client-side routing → index.html), or a build hint if absent."""
    if full_path.startswith("api/") or full_path == "api" or full_path.startswith("ws/"):
        return JSONResponse({"error": "not found"}, status_code=404)
    if full_path:  # a real file at dist root (favicon, vite.svg, …)
        candidate = os.path.normpath(os.path.join(WEB_DIST, full_path))
        if candidate.startswith(WEB_DIST) and os.path.isfile(candidate):
            return FileResponse(candidate)
    index = os.path.join(WEB_DIST, "index.html")
    if os.path.exists(index):
        return FileResponse(index)
    return JSONResponse(
        {"error": "frontend not built",
         "hint": "dev: `make lab-web` (Vite on :5175). prod: `make lab-build`, then reload here."},
        status_code=503)


def create_app(include_research: bool | None = None) -> FastAPI:
    """Build the Lab FastAPI application with explicit product vs. research boundaries.

    When `include_research` is False (or `MCPQOS_LAB_RESEARCH=0`), only product-facing
    routes (`product_router`) are mounted; research-only stack orchestration, load
    generators, experiments, traces, and publication figures (`research_router`) are omitted.
    """
    research = (os.environ.get("MCPQOS_LAB_RESEARCH", "1") != "0"
                if include_research is None else bool(include_research))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        task = asyncio.create_task(_poll_telemetry()) if research else None
        try:
            yield
        finally:
            if task is not None:
                task.cancel()
            _kill_all()

    inst = FastAPI(title="mcp-qos-research-lab" if research else "mcp-qos-lab-product",
                   version="0.1.0", lifespan=lifespan)
    inst.state.research_enabled = research
    # The lab starts processes and forwards to the gateway's control API, so it answers only
    # local requests and refuses web pages from other sites (see dataplane/admin_guard.py).
    inst.add_middleware(LocalOnlyMiddleware)
    inst.include_router(product_router)
    if research:
        inst.include_router(research_router)
        if os.path.isdir(PAPER_DIR):
            inst.mount("/paper/figures", StaticFiles(directory=PAPER_DIR), name="paper")
    if os.path.isdir(os.path.join(WEB_DIST, "assets")):
        inst.mount("/assets", StaticFiles(directory=os.path.join(WEB_DIST, "assets")), name="assets")
    inst.add_api_route("/{full_path:path}", spa, methods=["GET"], include_in_schema=False)
    return inst


app = create_app()
product_app = create_app(include_research=False)
