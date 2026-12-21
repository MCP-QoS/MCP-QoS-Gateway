"""
mcpqos — the MCP-QoS command-line interface.

A thin, honest wrapper over the runtime and the experiment harnesses. Standard-library only.

    mcpqos doctor              # check your environment is ready
    mcpqos serve               # run the runtime: reference server + proxy + controller
    mcpqos scan <target>       # trust-score an MCP server (poisoning / rug-pull / A-F grade)
    mcpqos benchmark e7        # run an experiment end to end (smoke|e7|e9|e13|e15|...)
    mcpqos lab                 # launch the Research Lab UI
    mcpqos version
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

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION = "0.0.1"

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
        tag = "" if present else f"  {DIM}(needed for experiments/figures){RST}"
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
        print(f"{GREEN}Ready.{RST} Try:  mcpqos serve   or   mcpqos benchmark smoke")
        return 0
    print(f"{YEL}Some core checks failed.{RST} Run  make venv  to install dependencies.")
    return 1


def _module_present(mod: str) -> bool:
    try:
        import_module(mod); return True
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------------------- serve
def cmd_serve(args) -> int:
    """Bring up the runtime: reference MCP server + MCP-QoS proxy + (optionally) the controller."""
    env = {**os.environ, "PYTHONPATH": ROOT}
    if args.api_stub:
        env["API_STUB_URL"] = f"http://127.0.0.1:{API_PORT}/call"
    procs: list[subprocess.Popen] = []

    def spawn(name, argv, extra_env=None):
        e = {**env, **(extra_env or {})}
        p = subprocess.Popen(argv, cwd=ROOT, env=e)
        procs.append(p)
        print(f"  {GREEN}✓{RST} {name}  (pid {p.pid})")
        return p

    print(f"{DIM}MCP-QoS {VERSION} — starting runtime{RST}\n")
    u = [_py(), "-m", "uvicorn", "--host", args.host]
    # Only the gateway listens on --host; the backends behind it stay on loopback, so agents
    # cannot bypass admission by calling them directly.
    local = [_py(), "-m", "uvicorn", "--host", "127.0.0.1"]
    if args.host not in ("127.0.0.1", "localhost", "::1") and not os.environ.get("MCPQOS_ADMIN_TOKEN"):
        print(f"{DIM}note: the control API stays local-only; set MCPQOS_ADMIN_TOKEN to manage it "
              f"from other hosts{RST}")
    if args.api_stub:
        spawn(f"api stub        :{API_PORT}", local + ["backends.api_stub.server:app", "--port", str(API_PORT)],
              {"API_CONCURRENCY": str(args.api_concurrency)})
    spawn(f"reference server :{SERVER_PORT}", local + ["mcp_servers.reference_server:app", "--port", str(SERVER_PORT)])
    time.sleep(1.0)
    spawn(f"MCP-QoS proxy    :{PROXY_PORT}", u + ["dataplane.proxy:app", "--port", str(PROXY_PORT)],
          {"QOS_ENABLED": "1" if args.qos else "0",
           "MCP_SERVER_URL": f"http://127.0.0.1:{SERVER_PORT}/mcp"})
    if args.controller:
        time.sleep(1.0)
        spawn("QPC controller", [_py(), "-m", "control.qpc_controller", "--proxy",
                                  f"http://127.0.0.1:{PROXY_PORT}", "--interval", "1.0", "--dwell", "3"])

    print(f"\n  MCP endpoint:  {GREEN}http://{args.host}:{PROXY_PORT}/mcp{RST}")
    print(f"  control API:   http://{args.host}:{PROXY_PORT}/control/state")
    print(f"\n{DIM}Point your agents' MCP client at the endpoint above. Ctrl-C to stop.{RST}")

    def shutdown(*_):
        for p in procs:
            p.terminate()
        for p in procs:
            try:
                p.wait(timeout=5)
            except Exception:  # noqa: BLE001
                p.kill()
        sys.exit(0)

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)
    while True:
        time.sleep(1)
        if any(p.poll() is not None for p in procs):
            print(f"{RED}a component exited; shutting down.{RST}")
            shutdown()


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
          "MCPQoS-A-SLO-Framework-for-Multi-Agent-MCP-Infrastructures\n"
          "  cd MCPQoS-* && pip install -e .\n"
          f"{DIM}(the runtime — `mcpqos serve` — works from the pip install alone.){RST}")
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
        from trust.scanner import scan, render_text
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
        from trust.discovery import discover_agents, flat_servers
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
        from trust.scanner import scan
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


# ----------------------------------------------------------------------------- main
def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="mcpqos", description="MCP-QoS — QoS runtime for MCP tool serving")
    p.add_argument("-V", "--version", action="version", version=f"mcpqos {VERSION}")
    sub = p.add_subparsers(dest="cmd")

    sub.add_parser("doctor", help="check your environment is ready").set_defaults(func=cmd_doctor)

    s = sub.add_parser("serve", help="run the runtime (reference server + proxy + controller)")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--no-controller", dest="controller", action="store_false", help="proxy only, no QPC")
    s.add_argument("--no-qos", dest="qos", action="store_false", help="start with enforcement off (baseline)")
    s.add_argument("--api-stub", action="store_true", help="also start the rate-limited API stub backend")
    s.add_argument("--api-concurrency", type=int, default=8)
    s.set_defaults(func=cmd_serve, controller=True, qos=True)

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
        func=lambda _a: (print(f"mcpqos {VERSION}"), 0)[1])

    args = p.parse_args(argv)
    if not getattr(args, "func", None):
        p.print_help(); return 0
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
