"""
mcp-qos — the MCP-QoS command-line interface (`mcpqos` is the same command).

    mcp-qos serve                          # gateway + QPC controller (add --demo for demo server)
    mcp-qos serve --upstream URL           # put your own MCP server behind the gateway
    mcp-qos status                         # health, upstreams, caps of a running gateway
    mcp-qos config                         # effective configuration
    mcp-qos doctor                         # check your environment is ready
    mcp-qos scan <target>                  # trust-score an MCP server (A-F grade)
    mcp-qos agents                         # find local agents and their MCP servers
    mcp-qos benchmark e7                   # research: run an experiment (source checkout only)
    mcp-qos lab                            # research: Research Lab UI (source checkout only)
    mcp-qos version
"""
from __future__ import annotations

import argparse
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from importlib import import_module

from mcpqos import __version__ as VERSION

PKG_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # .../mcpqos
REPO_ROOT = os.path.dirname(PKG_DIR)
# A source checkout has the research tree next to the package; a pip install does not.
IN_REPO = os.path.isdir(os.path.join(REPO_ROOT, "experiments")) and os.path.isfile(
    os.path.join(REPO_ROOT, "pyproject.toml"))
ROOT = REPO_ROOT   # research commands (benchmark, lab) run from here
# Components run from the repo in a checkout (unchanged behaviour), else from the caller's dir.
WORK_DIR = REPO_ROOT if IN_REPO else os.getcwd()
CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".mcpqos")

# component -> (module:app, default port, env)
PROXY_PORT = int(os.environ.get("MCPQOS_PROXY_PORT", "8010"))
SERVER_PORT = int(os.environ.get("MCPQOS_SERVER_PORT", "8001"))
API_PORT = int(os.environ.get("MCPQOS_API_PORT", "8002"))

GREEN, RED, YEL, DIM, RST = "\033[32m", "\033[31m", "\033[33m", "\033[2m", "\033[0m"


def _tick(ok: bool) -> str:
    return f"{GREEN}✓{RST}" if ok else f"{RED}✗{RST}"


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def _py() -> str:
    """The interpreter to run components with — prefer the repo venv if present."""
    venv = os.path.join(ROOT, ".venv", "bin", "python")
    return venv if os.path.exists(venv) else sys.executable


# --------------------------------------------------------------------------- doctor
def cmd_doctor(_args) -> int:
    print(f"{DIM}MCP-QoS {VERSION} — environment check{RST}\n")
    ok = True

    pyok = sys.version_info >= (3, 11)
    print(f"  {_tick(pyok)} Python {sys.version.split()[0]} (need ≥ 3.11)")
    ok &= pyok

    for mod in ("fastapi", "uvicorn", "httpx"):
        present = _module_present(mod)
        print(f"  {_tick(present)} import {mod}")
        ok &= present
    for mod in ("numpy", "scipy", "matplotlib", "simpy"):
        present = _module_present(mod)
        tag = "" if present else f"  {DIM}(optional, research only: pip install \"mcp-qos[research]\"){RST}"
        print(f"  {_tick(present)} import {mod}{tag}")

    for name, port in (("proxy", PROXY_PORT), ("reference server", SERVER_PORT), ("api stub", API_PORT)):
        free = _port_free(port)
        print(f"  {_tick(free)} port {port} free ({name}){'' if free else f'  {YEL}in use{RST}'}")

    for tool, why in (("psql", "measured PostgreSQL experiments"), ("npx", "real MCP-server experiments"),
                      ("node", "Research Lab UI")):
        have = shutil.which(tool) is not None
        print(f"  {_tick(have)} {tool} on PATH  {DIM}(optional: {why}){RST}")

    print()
    if ok:
        print(f"{GREEN}Ready.{RST} Try:  mcp-qos serve")
        return 0
    print(f"{YEL}Some core checks failed.{RST} Reinstall with  pip install mcp-qos  "
          "(or  make venv  in a source checkout).")
    return 1


def _module_present(mod: str) -> bool:
    try:
        import_module(mod); return True
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------------------- serve
def parse_upstream_specs(urls: list[str], names: list[str], stdio_cmds: list[str]) -> list[dict]:
    """Validate `--upstream` / `--upstream-name` / `--upstream-stdio` before anything starts.

    HTTP upstreams must be absolute http(s) URLs with a host. stdio upstreams are split into an
    argument list with shlex (never run through a shell) and must name a program listed in
    MCPQOS_STDIO_ALLOWLIST. The gateway re-checks both when it registers them (private-address
    policy, metadata addresses, allowlist), so this is an early, clear error, not the only check.
    Raises ValueError with a message for the user.
    """
    from urllib.parse import urlsplit

    from mcpqos.dataplane import admin_guard

    if len(names) > len(urls) + len(stdio_cmds):
        raise ValueError("more --upstream-name values than upstreams")
    specs: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for url in urls:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError(f"--upstream must be an http(s) URL with a host, got {url!r}")
        specs.append({"transport": "http", "target": url})
    for cmd in stdio_cmds:
        try:
            argv = admin_guard.stdio_command(cmd)   # no shell; program must be allowlisted
        except PermissionError as e:
            raise ValueError(f"--upstream-stdio {cmd!r}: {e}") from None
        specs.append({"transport": "stdio", "target": cmd, "argv": argv})
    for i, spec in enumerate(specs):
        key = (spec["transport"], spec["target"])
        if key in seen:
            raise ValueError(f"upstream given twice: {spec['target']}")
        seen.add(key)
        spec["name"] = names[i] if i < len(names) else ""
    return specs


def parse_caps(values: list[str]) -> dict[str, int]:
    """`--cap BACKEND=N` (repeatable) -> {backend: N}. N must be a positive integer."""
    caps: dict[str, int] = {}
    for v in values:
        backend, sep, n = v.partition("=")
        if not sep or not backend.strip() or not n.strip().isdigit() or int(n) < 1:
            raise ValueError(f"--cap must look like BACKEND=N with N >= 1, got {v!r}")
        caps[backend.strip()] = int(n)
    return caps


def _wait_healthy(base: str, timeout_s: float = 15.0) -> dict | None:
    import httpx
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            r = httpx.get(f"{base}/healthz", timeout=1.0)
            if r.status_code == 200:
                return r.json()
        except Exception:  # noqa: BLE001 -- not up yet
            pass
        time.sleep(0.25)
    return None


def _admin(method: str, base: str, path: str, body: dict | None = None, timeout: float = 60.0):
    import httpx

    from mcpqos.dataplane.admin_guard import admin_headers
    return httpx.request(method, f"{base}{path}", json=body, headers=admin_headers(), timeout=timeout)


def cmd_serve(args) -> int:
    """Start the gateway: MCP-QoS proxy + QPC controller (unless --no-controller). The bundled
    reference demo server is started only when --demo is passed."""
    try:
        specs = parse_upstream_specs(args.upstream, args.upstream_name, args.upstream_stdio)
        caps = parse_caps(args.cap)
    except ValueError as e:
        print(f"{RED}error:{RST} {e}")
        return 2
    if args.api_stub and not IN_REPO:
        print(f"{RED}error:{RST} --api-stub needs the source repository (backends/ is not installed)")
        return 2

    port = args.port
    admin_port = args.admin_port
    if admin_port is not None:
        if admin_port < 0 or admin_port > 65535:
            print(f"{RED}error:{RST} --admin-port must be between 1 and 65535")
            return 2
        if admin_port == port:
            print(f"{RED}error:{RST} --admin-port ({admin_port}) must differ from --port ({port})")
            return 2
    else:
        raw_ap = os.environ.get("MCPQOS_ADMIN_PORT", "").strip()
        admin_port = int(raw_ap) if raw_ap.isdigit() else 0
    env = {**os.environ, "PYTHONPATH": REPO_ROOT if IN_REPO else os.environ.get("PYTHONPATH", "")}
    if args.api_stub:
        env["API_STUB_URL"] = f"http://127.0.0.1:{API_PORT}/call"
    procs: list[subprocess.Popen] = []
    demo = bool(args.demo)

    def spawn(name, argv, extra_env=None):
        e = {**env, **(extra_env or {})}
        p = subprocess.Popen(argv, cwd=WORK_DIR, env=e)
        procs.append(p)
        print(f"  {GREEN}✓{RST} {name}  (pid {p.pid})")
        return p

    def shutdown(*_):
        for p in procs:
            p.terminate()
        for p in procs:
            try:
                p.wait(timeout=5)
            except Exception:  # noqa: BLE001
                p.kill()
        sys.exit(0)

    # Print each line as it is written: the components share this terminal, and a redirected
    # stdout would otherwise hold the start-up summary back behind their output.
    sys.stdout.reconfigure(line_buffering=True)
    print(f"{DIM}MCP-QoS {VERSION} — starting the gateway{RST}\n")
    # The controller polls /control/state every second; per-request access logs would bury the
    # terminal, so the gateway logs warnings and errors only (`mcp-qos status` shows traffic).
    u = [_py(), "-m", "uvicorn", "--host", args.host, "--no-access-log"]
    # Only the gateway listens on --host; the backends behind it stay on loopback, so agents
    # cannot bypass admission by calling them directly.
    local = [_py(), "-m", "uvicorn", "--host", "127.0.0.1", "--no-access-log"]
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        if not os.environ.get("MCPQOS_MCP_TOKEN"):
            print(f"{YEL}warning:{RST} the MCP endpoint is reachable from other hosts and has no "
                  "authentication; set MCPQOS_MCP_TOKEN or put it behind a trusted network/proxy "
                  "(see SECURITY.md)")
        if not os.environ.get("MCPQOS_ADMIN_TOKEN") and not admin_port:
            print(f"{DIM}note: the management API stays local-only; set MCPQOS_ADMIN_TOKEN to "
                  f"manage it from other hosts (or use --admin-port){RST}")
    if args.api_stub:
        spawn(f"api stub         :{API_PORT}",
              local + ["backends.api_stub.server:app", "--port", str(API_PORT)],
              {"API_CONCURRENCY": str(args.api_concurrency)})
    if demo:
        spawn(f"demo MCP server  :{SERVER_PORT}",
              local + ["mcpqos.mcp_servers.reference_server:app", "--port", str(SERVER_PORT)])
        time.sleep(1.0)
    gw_env = {"QOS_ENABLED": "1" if args.qos else "0",
              "MCP_SERVER_URL": (f"http://127.0.0.1:{SERVER_PORT}/mcp" if demo
                                 else os.environ.get("MCP_SERVER_URL", ""))}
    if admin_port:
        gw_env["MCPQOS_ADMIN_PORT"] = str(admin_port)
    spawn(f"gateway          :{port}", u + ["mcpqos.dataplane.proxy:app", "--port", str(port)],
          gw_env)
    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    base = f"http://127.0.0.1:{port}"
    admin_base = f"http://127.0.0.1:{admin_port}" if admin_port else base
    health = _wait_healthy(base)
    if health is None or (admin_port and _wait_healthy(admin_base) is None):
        print(f"{RED}the gateway did not become healthy on {base}; shutting down.{RST}")
        shutdown()

    for spec in specs:
        label = spec["name"] or spec["target"]
        try:
            r = _admin("POST", admin_base, "/control/upstreams",
                       {"name": spec["name"], "transport": spec["transport"],
                        "target": spec["target"]})
            up = (r.json() or {}).get("upstream") or {}
            if r.status_code == 200:
                print(f"  {GREEN}✓{RST} upstream {label}: {up.get('status')}, "
                      f"{len(up.get('tools') or [])} tools")
            else:
                detail = up.get("detail") or (r.json() or {}).get("error") or r.text[:200]
                print(f"  {RED}✗{RST} upstream {label}: {detail}")
        except Exception as e:  # noqa: BLE001 -- report and keep the gateway running
            print(f"  {RED}✗{RST} upstream {label}: {type(e).__name__}: {e}")

    if caps:
        try:
            _admin("POST", admin_base, "/control/config", {"caps": caps})
            print(f"  {GREEN}✓{RST} fixed caps: " + ", ".join(f"{b}={n}" for b, n in caps.items()))
        except Exception as e:  # noqa: BLE001
            print(f"  {RED}✗{RST} could not set caps: {e}")

    if args.controller:
        spawn("QPC controller", [_py(), "-m", "mcpqos.control.qpc_controller", "--proxy", admin_base,
                                  "--interval", "1.0", "--dwell", "3"])

    n_up, n_tools = 0, 0
    try:
        ups = _admin("GET", admin_base, "/control/upstreams", timeout=5.0).json().get("upstreams", [])
        n_up = sum(1 for x in ups if x.get("status") == "ready")
        n_tools = sum(len(x.get("tools") or []) for x in ups if x.get("status") == "ready")
    except Exception:  # noqa: BLE001
        pass
    shown_host = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
    endpoint = f"http://{shown_host}:{port}/mcp"
    console_port = admin_port or port
    console_host = "127.0.0.1" if admin_port else shown_host
    console = ("off (MCPQOS_UI=0)" if os.environ.get("MCPQOS_UI", "1") == "0"
               else f"http://{console_host}:{console_port}/ui/")
    target = (f"{n_up} upstream server(s), {n_tools} tools" if n_up
              else ("demo MCP server (--demo)" if demo
                    else "no upstream configured (connect in console, --upstream, or --demo)"))
    ctl = ("QPC on (searching for each backend's limit)" if args.controller
           else ("off: fixed caps" if caps else "off: no caps set"))
    print(f"\n  MCP endpoint:  {GREEN}{endpoint}{RST}")
    print(f"  console:       {console}")
    if admin_port:
        print(f"  admin API:     http://127.0.0.1:{admin_port} (loopback only)")
    print(f"  serving:       {target}")
    print(f"  QoS:           {'on' if args.qos else 'off (plain forwarding)'}")
    print(f"  controller:    {ctl}")
    state_file = os.environ.get("MCPQOS_GATEWAY_STATE", os.path.join(CONFIG_DIR, "gateway.json"))
    print(f"  state files:   {os.path.dirname(state_file)}  {DIM}(mcp-qos config lists them){RST}")
    print(f"  status:        mcp-qos status --port {admin_port or port}")
    print(f"\n{DIM}Next: connect an MCP client, e.g.{RST}")
    print(f"  claude mcp add --transport http mcp-qos {endpoint} --header \"X-Agent-Tier: interactive\"")
    print(f"{DIM}Ctrl-C to stop.{RST}")

    while True:
        time.sleep(1)
        if any(p.poll() is not None for p in procs):
            print(f"{RED}a component exited; shutting down.{RST}")
            shutdown()


# ---------------------------------------------------------------------- status/config
def cmd_status(args) -> int:
    """Print the running gateway's health, upstreams, caps and recent per-tier latency."""
    base = args.url or f"http://127.0.0.1:{args.port}"
    try:
        import httpx
        health = httpx.get(f"{base}/healthz", timeout=3.0).json()
    except Exception as e:  # noqa: BLE001
        print(f"{RED}✗{RST} no gateway at {base} ({type(e).__name__})")
        return 1
    print(f"{GREEN}✓{RST} gateway at {base}  {DIM}(MCP-QoS {VERSION} client){RST}")
    print(f"  QoS enforcement: {'on' if health.get('qos_enabled') else 'off'}"
          f" · trust layer: {'on' if health.get('trust_enabled') else 'off'}")
    try:
        state = _admin("GET", base, "/control/state", timeout=5.0)
        ups = _admin("GET", base, "/control/upstreams", timeout=5.0)
    except Exception as e:  # noqa: BLE001
        print(f"  {YEL}management API unavailable:{RST} {e}")
        return 0
    if state.status_code != 200:
        print(f"  {YEL}management API refused ({state.status_code}); set MCPQOS_ADMIN_TOKEN{RST}")
        return 0
    s = state.json()
    upl = ups.json().get("upstreams", []) if ups.status_code == 200 else []
    if upl:
        print("  upstreams:")
        for x in upl:
            print(f"    - {x.get('name')}: {x.get('status')}, {len(x.get('tools') or [])} tools")
    else:
        print(f"  upstreams: none registered (forwarding to {health.get('target')})")
    gates = (s.get("config") or {}).get("gates") or {}
    if gates:
        print("  admission caps:")
        for b, g in gates.items():
            cap = g.get("capacity", g.get("cap")) if isinstance(g, dict) else g
            print(f"    - {b}: {cap}")
    else:
        print("  admission caps: none set")
    tiers = s.get("per_tier") or {}
    if tiers:
        print(f"  last {s.get('window_s')} s:")
        for t, m in tiers.items():
            print(f"    - {t:11} {m.get('rate_rps', 0):7.1f} req/s   p99 {m.get('p99_ms', 0):7.0f} ms"
                  f"   queue {m.get('mean_queue_ms', 0):6.0f} ms   ok {100 * m.get('ok_frac', 0):.0f}%")
    else:
        print(f"  {DIM}waiting for MCP traffic{RST}")
    return 0


def config_items() -> list[tuple[str, str, str]]:
    """(name, effective value, meaning) for the settings the gateway reads at start-up."""
    def env(name: str, default: str) -> str:
        return os.environ.get(name, default)
    token = "set" if os.environ.get("MCPQOS_ADMIN_TOKEN") else "unset"
    mcp_tok = "set" if os.environ.get("MCPQOS_MCP_TOKEN") else "unset"
    ag_toks = "set" if os.environ.get("MCPQOS_AGENT_TOKENS") else "unset"
    ag_key = "set" if os.environ.get("MCPQOS_AGENT_SIGNING_KEY") else "unset"
    return [
        ("MCPQOS_PROXY_PORT", env("MCPQOS_PROXY_PORT", "8010"), "gateway port (or serve --port)"),
        ("MCPQOS_ADMIN_PORT", env("MCPQOS_ADMIN_PORT", ""), "optional loopback-only port for /control and /ui"),
        ("MCPQOS_SERVER_PORT", env("MCPQOS_SERVER_PORT", "8001"), "demo MCP server port"),
        ("MCPQOS_ADMIN_TOKEN", token, "token for the management API from other hosts"),
        ("MCPQOS_ADMIN_LOOPBACK", env("MCPQOS_ADMIN_LOOPBACK", "1"), "0 = require the token locally too"),
        ("MCPQOS_MCP_TOKEN", mcp_tok, "optional bearer token required on /mcp"),
        ("MCPQOS_AGENT_TOKENS", ag_toks, "optional per-agent identity tokens (agent=tok or JSON)"),
        ("MCPQOS_AGENT_SIGNING_KEY", ag_key, "optional HMAC key for signed per-agent tokens"),
        ("MCPQOS_ALLOWED_ORIGINS", env("MCPQOS_ALLOWED_ORIGINS", ""), "extra browser origins"),
        ("MCPQOS_STDIO_ALLOWLIST", env("MCPQOS_STDIO_ALLOWLIST", ""), "programs a stdio upstream may run"),
        ("MCPQOS_UPSTREAM_ALLOW_PRIVATE", env("MCPQOS_UPSTREAM_ALLOW_PRIVATE", "0"), "1 = allow private-network upstreams"),
        ("MCPQOS_UPSTREAM_ALLOW_HOSTS", env("MCPQOS_UPSTREAM_ALLOW_HOSTS", ""), "hosts exempt from the address check"),
        ("MCPQOS_UPSTREAM_DNS_RECHECK", env("MCPQOS_UPSTREAM_DNS_RECHECK", "1"), "1 = re-check upstream DNS before HTTP RPCs"),
        ("MCPQOS_MAX_RESPONSE_BYTES", env("MCPQOS_MAX_RESPONSE_BYTES", "10485760"), "max upstream reply bytes (0 = unlimited)"),
        ("TRUST_ENABLED", env("TRUST_ENABLED", "0"), "1 = scan tools and score calls"),
        ("TRUST_MODE", env("TRUST_MODE", "monitor"), "monitor | guard | strict"),
        ("MCPQOS_GATEWAY_STATE", env("MCPQOS_GATEWAY_STATE", os.path.join(CONFIG_DIR, "gateway.json")), "registered upstreams"),
        ("MCPQOS_ASSIGNMENTS_PATH", env("MCPQOS_ASSIGNMENTS_PATH", os.path.join(CONFIG_DIR, "assignments.json")), "agent/tool tiers"),
        ("MCPQOS_SESSIONS_PATH", env("MCPQOS_SESSIONS_PATH", os.path.join(CONFIG_DIR, "sessions.json")), "agents seen"),
        ("MCPQOS_STATE_DIR", env("MCPQOS_STATE_DIR", CONFIG_DIR), "controller probe state"),
    ]


def cmd_config(args) -> int:
    """Show the effective configuration (environment variables and state-file paths)."""
    items = config_items()
    if args.json:
        import json as _json
        print(_json.dumps({k: v for k, v, _ in items}, indent=2))
        return 0
    print(f"{DIM}MCP-QoS {VERSION} — effective configuration (from the environment){RST}\n")
    for k, v, why in items:
        print(f"  {k:30} {v or DIM + '(empty)' + RST}  {DIM}{why}{RST}")
    return 0


# ------------------------------------------------------------------------ benchmark
BENCHMARKS = {
    "smoke": ("scripts/smoke_test.py", "Gate G0 — end-to-end round trip"),
    "e6":    ("scripts/validate_model.sh", "RQ2 — queueing-model validation"),
    "e7":    ("scripts/run_e7.sh", "RQ4 — controller vs static caps"),
    "e9":    ("scripts/run_e9.sh", "RQ6 — adaptation under a capacity shift"),
    "e11":   ("scripts/run_e11.sh", "RQ7 — real off-the-shelf MCP servers"),
    "e12":   ("scripts/run_e12.sh", "RQ7 — blind capacity ID (PostgreSQL pool)"),
    "e13":   (None, "RQ8 — mechanism ablation"),
    "e15":   ("scripts/run_e15.sh", "E15 — blind capacity ID (rate-limited API)"),
}


def _needs_repo(marker: str) -> bool:
    """Benchmarks and the Lab live in the source repo (scripts/, experiments/, lab/), not in the
    pip wheel. Return True (and print guidance) if the source tree is not available."""
    if os.path.exists(os.path.join(ROOT, marker)):
        return False
    print(f"{YEL}This command needs the MCP-QoS source repo{RST} (not shipped in the wheel).\n"
          "  git clone https://github.com/MCP-QoS/"
          "MCP-QoS-Gateway\n"
          "  cd MCP-QoS-Gateway && pip install -e .\n"
          f"{DIM}(the gateway — `mcp-qos serve` — works from the pip install alone.){RST}")
    return True


def cmd_benchmark(args) -> int:
    name = args.name
    if name not in BENCHMARKS:
        print(f"unknown benchmark '{name}'. Choices: {', '.join(BENCHMARKS)}"); return 2
    if _needs_repo("scripts/smoke_test.py"):
        return 2
    driver, desc = BENCHMARKS[name]
    print(f"{DIM}running {name}: {desc}{RST}\n")
    env = {**os.environ, "PYTHONPATH": ROOT}
    if name == "e13":
        argv = [_py(), "-m", "experiments.e13_ablation"]
    elif driver.endswith(".py"):
        argv = [_py(), os.path.join(ROOT, driver)]
    else:
        argv = ["bash", os.path.join(ROOT, driver)]
    return subprocess.call(argv, cwd=ROOT, env=env)


# ----------------------------------------------------------------------------- scan
def cmd_scan(args) -> int:
    """Trust-score an MCP server: connect, list tools, scan for poisoning / rug-pull, grade.

    Sources (auto-detected from the target, or forced with --http/--stdio/--file):
        mcpqos scan http://127.0.0.1:8010/mcp
        mcpqos scan --stdio "npx -y @modelcontextprotocol/server-filesystem /tmp"
        mcpqos scan examples/poisoned_tools.json
    """
    try:
        from mcpqos.trust.scanner import render_text, scan
    except Exception as e:  # noqa: BLE001
        print(f"{RED}trust layer unavailable:{RST} {e}")
        return 2

    target = args.target
    if args.http:
        source = "http"
    elif args.stdio:
        source = "stdio"
    elif args.file:
        source = "file"
    elif target.startswith(("http://", "https://")):
        source = "http"
    elif os.path.exists(target):
        source = "file"
    else:
        source = "stdio"

    try:
        card = scan(source, target, name=args.name, pin=not args.no_pin)
    except Exception as e:  # noqa: BLE001
        print(f"{RED}scan failed{RST} ({source} {target}): {e}")
        return 2

    if args.json:
        import json as _json
        print(_json.dumps(card.as_dict(), indent=2))
    else:
        print(render_text(card, color=sys.stdout.isatty()))

    # Exit non-zero if the grade is worse than --fail-under (handy for CI gating).
    order = ["A", "B", "C", "D", "F"]
    if args.fail_under and order.index(card.grade) > order.index(args.fail_under.upper()):
        print(f"\n{YEL}grade {card.grade} is below threshold {args.fail_under.upper()}{RST}")
        return 1
    return 0


# ---------------------------------------------------------------------------- agents
def cmd_agents(args) -> int:
    """Discover AI agents installed on this machine and the MCP servers they're configured to
    trust; optionally trust-scan each one (`--scan`)."""
    try:
        from mcpqos.trust.discovery import discover_agents, flat_servers
    except Exception as e:  # noqa: BLE001
        print(f"{RED}trust layer unavailable:{RST} {e}")
        return 2

    agents = discover_agents(include_empty=args.all)
    if args.json and not args.scan:
        import json as _json
        print(_json.dumps(agents, indent=2)); return 0

    if not agents:
        print(f"{YEL}No agent configs found.{RST} (try --all to list probed locations)")
        return 0

    for a in agents:
        mark = _tick(a["installed"])
        print(f"\n{mark} {a['agent']}  {DIM}{a['config_path']}{RST}")
        if not a["servers"]:
            print(f"    {DIM}(no MCP servers configured){RST}")
        for s in a["servers"]:
            print(f"    - {s['name']:18} {DIM}{s['transport']:5}{RST} {s['target'][:64]}  {DIM}{s['scope']}{RST}")

    if args.scan:
        from mcpqos.trust.scanner import scan
        servers = flat_servers(agents)
        print(f"\n{DIM}scanning {len(servers)} unique server(s)…{RST}")
        order = ["A", "B", "C", "D", "F"]
        worst = "A"
        for s in servers:
            src = "stdio" if s["transport"] == "stdio" else "http"
            try:
                card = scan(src, s["target"], name=s["name"])
                gc = GREEN if card.grade in ("A", "B") else (YEL if card.grade in ("C", "D") else RED)
                print(f"  {gc}{card.grade}{RST}  {s['name']:18} {DIM}{s['agent']}{RST}  "
                      f"{card.score}/100 · {len(card.findings)} findings")
                if order.index(card.grade) > order.index(worst):
                    worst = card.grade
            except Exception as e:  # noqa: BLE001
                print(f"  {RED}?{RST}  {s['name']:18} {DIM}scan failed: {e}{RST}")
        print(f"\n{DIM}worst grade across your agents' servers:{RST} {worst}")
    return 0


# ------------------------------------------------------------------------------ lab
def cmd_lab(args) -> int:
    if _needs_repo("lab/server.py"):
        return 2
    env = {**os.environ, "PYTHONPATH": ROOT}
    print(f"{DIM}MCP-QoS Research Lab -> http://127.0.0.1:{args.port}{RST}")
    print(f"{DIM}(run `make lab-build` once to build the React app){RST}\n")
    return subprocess.call([_py(), "-m", "uvicorn", "lab.server:app", "--host", "127.0.0.1",
                            "--port", str(args.port)], cwd=ROOT, env=env)


def cmd_token(args) -> int:
    """Mint a signed per-agent token for Stage 3 agent authentication (S1)."""
    from mcpqos.dataplane.security import mint_agent_token
    try:
        tok = mint_agent_token(args.agent, key=args.key)
    except ValueError as e:
        print(f"{RED}error:{RST} {e}")
        return 2
    print(tok)
    return 0


# ----------------------------------------------------------------------------- main
def main(argv=None) -> int:
    prog = os.path.basename(sys.argv[0]) if sys.argv and sys.argv[0] else "mcp-qos"
    if prog not in ("mcp-qos", "mcpqos"):
        prog = "mcp-qos"
    p = argparse.ArgumentParser(prog=prog,
                                description="MCP-QoS — a Quality-of-Service gateway for MCP servers")
    p.add_argument("-V", "--version", action="version", version=f"mcp-qos {VERSION}")
    sub = p.add_subparsers(dest="cmd")

    sub.add_parser("doctor", help="check your environment is ready").set_defaults(func=cmd_doctor)

    s = sub.add_parser("serve", help="start the gateway (add --demo for the reference demo server)")
    s.add_argument("--host", default="127.0.0.1", help="address the MCP endpoint listens on")
    s.add_argument("--port", type=int, default=PROXY_PORT, help=f"gateway port (default {PROXY_PORT})")
    s.add_argument("--admin-port", type=int, default=None, metavar="PORT",
                   help="serve /control/* and /ui/ on a separate loopback-only port")
    s.add_argument("--demo", action="store_true",
                   help="also start the bundled reference demo MCP server")
    s.add_argument("--upstream", action="append", default=[], metavar="URL",
                   help="HTTP MCP server to put behind the gateway (repeatable)")
    s.add_argument("--upstream-stdio", action="append", default=[], metavar="COMMAND",
                   help="stdio MCP server to start, e.g. \"npx -y pkg\"; split without a shell, "
                        "program must be in MCPQOS_STDIO_ALLOWLIST (repeatable)")
    s.add_argument("--upstream-name", action="append", default=[], metavar="NAME",
                   help="name for the upstream given in the same position (repeatable)")
    s.add_argument("--cap", action="append", default=[], metavar="BACKEND=N",
                   help="fixed admission cap for a backend (repeatable); use with --no-controller")
    s.add_argument("--no-controller", dest="controller", action="store_false",
                   help="no QPC: caps stay fixed")
    s.add_argument("--no-qos", dest="qos", action="store_false", help="start with enforcement off (baseline)")
    s.add_argument("--api-stub", action="store_true",
                   help="also start the rate-limited API stub backend (source checkout only)")
    s.add_argument("--api-concurrency", type=int, default=8)
    s.set_defaults(func=cmd_serve, controller=True, qos=True)

    st = sub.add_parser("status", help="show a running gateway's health, upstreams and caps")
    st.add_argument("--port", type=int, default=PROXY_PORT)
    st.add_argument("--url", default=None, help="gateway base URL (overrides --port)")
    st.set_defaults(func=cmd_status)

    cf = sub.add_parser("config", help="show the effective configuration")
    cf.add_argument("--json", action="store_true")
    cf.set_defaults(func=cmd_config)

    tk = sub.add_parser("token", help="mint a signed per-agent token (uses MCPQOS_AGENT_SIGNING_KEY)")
    tk.add_argument("agent", help="agent name to bind into the token")
    tk.add_argument("--key", default=None, help="signing key (defaults to MCPQOS_AGENT_SIGNING_KEY)")
    tk.set_defaults(func=cmd_token)

    sc = sub.add_parser("scan", help="trust-score an MCP server (poisoning / rug-pull / A-F grade)")
    sc.add_argument("target", help="URL, stdio command, or path to a tools/list JSON")
    sc.add_argument("--http", action="store_true", help="force HTTP source")
    sc.add_argument("--stdio", action="store_true", help="force stdio source (spawn the command)")
    sc.add_argument("--file", action="store_true", help="force file source (saved tools/list JSON)")
    sc.add_argument("--name", default=None, help="label for the server in the scorecard")
    sc.add_argument("--json", action="store_true", help="emit the scorecard as JSON")
    sc.add_argument("--no-pin", action="store_true", help="skip rug-pull pinning/registry update")
    sc.add_argument("--fail-under", default=None, metavar="GRADE",
                    help="exit non-zero if the grade is worse than this (A|B|C|D|F)")
    sc.set_defaults(func=cmd_scan)

    ag = sub.add_parser("agents", help="discover installed agents + their configured MCP servers")
    ag.add_argument("--scan", action="store_true", help="also trust-scan every discovered server")
    ag.add_argument("--all", action="store_true", help="list every probed location, even if absent")
    ag.add_argument("--json", action="store_true", help="emit discovery as JSON")
    ag.set_defaults(func=cmd_agents)

    b = sub.add_parser("benchmark", help="run an experiment end to end")
    b.add_argument("name", nargs="?", default="smoke", choices=list(BENCHMARKS))
    b.set_defaults(func=cmd_benchmark)

    lab = sub.add_parser("lab", help="launch the Research Lab UI")
    lab.add_argument("--port", type=int, default=8100)
    lab.set_defaults(func=cmd_lab)

    sub.add_parser("version", help="print version").set_defaults(
        func=lambda _a: (print(f"mcp-qos {VERSION}"), 0)[1])

    args = p.parse_args(argv)
    if not getattr(args, "func", None):
        p.print_help(); return 0
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
