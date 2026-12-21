"""Product/research separation (ADR-001): namespace, compatibility aliases, CLI, metadata."""
from __future__ import annotations

import importlib
import os
import re
import shutil
import subprocess
import sys
import tomllib

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Commit before the move to mcpqos/ (docs/architecture/REPOSITORY_AUDIT.md).
MOVE_BASE = "82b9cc7"
# Algorithmic modules whose behaviour the experiments depend on: after the move they may differ
# from MOVE_BASE only in import lines. (Other moved modules, e.g. proxy.py, may get fixes.)
MOVED = {
    **{f"control/{m}.py": f"mcpqos/control/{m}.py" for m in (
        "qpc_controller", "estimator", "optimizer", "qnetwork_model")},
    **{f"dataplane/{m}.py": f"mcpqos/dataplane/{m}.py" for m in (
        "scheduler", "classifier", "admin_guard", "assignments", "token_bucket")},
}
_IMPORT = re.compile(r"^\s*(from|import) \S+")


# --------------------------------------------------------------------- compatibility aliases
@pytest.mark.parametrize("old,new", [
    ("dataplane.proxy", "mcpqos.dataplane.proxy"),
    ("dataplane.scheduler", "mcpqos.dataplane.scheduler"),
    ("trust.poison", "mcpqos.trust.poison"),
    ("mcp_servers.reference_server", "mcpqos.mcp_servers.reference_server"),
    ("control.qpc_controller", "mcpqos.control.qpc_controller"),
    ("control.optimizer", "mcpqos.control.optimizer"),
    ("control.estimator", "mcpqos.control.estimator"),
    ("control.qnetwork_model", "mcpqos.control.qnetwork_model"),
])
def test_old_module_name_is_the_same_object(old, new):
    assert importlib.import_module(old) is importlib.import_module(new)


def test_old_package_names_resolve_to_new_packages():
    import dataplane
    import trust

    import mcpqos.dataplane
    import mcpqos.trust
    assert dataplane is mcpqos.dataplane
    assert trust is mcpqos.trust
    from trust import scan_tools                      # re-exported names still work
    assert scan_tools is mcpqos.trust.scan_tools


def test_research_modules_stay_in_control():
    gp = importlib.import_module("control.guarded_probe")
    assert gp.__name__ == "control.guarded_probe"
    from control import optimizer
    assert optimizer is importlib.import_module("mcpqos.control.optimizer")


def test_alias_keeps_real_spec_so_reload_works():
    proxy = importlib.import_module("dataplane.proxy")
    assert proxy.__spec__.name == "mcpqos.dataplane.proxy"
    assert importlib.reload(proxy) is proxy


def test_python_dash_m_old_controller_name_runs():
    out = subprocess.run([sys.executable, "-m", "control.qpc_controller", "--help"], cwd=ROOT,
                         env={**os.environ, "PYTHONPATH": ROOT}, capture_output=True, text=True,
                         timeout=60)
    assert out.returncode == 0, out.stderr
    assert "--proxy" in out.stdout


@pytest.mark.skipif(shutil.which("git") is None or not os.path.isdir(os.path.join(ROOT, ".git")),
                    reason="needs the git history")
@pytest.mark.parametrize("old,new", sorted(MOVED.items()))
def test_moved_file_changed_only_in_import_lines(old, new):
    """The move must not change any algorithm: only `from x`/`import x` lines may differ."""
    try:
        before = subprocess.run(["git", "show", f"{MOVE_BASE}:{old}"], cwd=ROOT, check=True,
                                capture_output=True, text=True).stdout.splitlines()
    except subprocess.CalledProcessError:
        pytest.skip(f"{MOVE_BASE} not in this clone")
    after = open(os.path.join(ROOT, new)).read().splitlines()
    assert len(before) == len(after), f"{new}: line count changed"
    for i, (a, b) in enumerate(zip(before, after), 1):
        if a != b:
            assert _IMPORT.match(a) and _IMPORT.match(b), f"{new}:{i} non-import change"
            assert b.replace("mcpqos.", "", 1) == a, f"{new}:{i}: {a!r} -> {b!r}"


# -------------------------------------------------------------------------------- metadata
def test_version_has_one_source():
    import mcpqos
    import mcpqos.cli
    from mcpqos.cli import main
    meta = tomllib.load(open(os.path.join(ROOT, "pyproject.toml"), "rb"))
    assert "version" not in meta["project"] and "version" in meta["project"]["dynamic"]
    assert meta["tool"]["setuptools"]["dynamic"]["version"] == {"attr": "mcpqos.__version__"}
    assert main.VERSION == mcpqos.cli.__version__ == mcpqos.__version__


def test_wheel_ships_only_the_mcpqos_namespace_and_core_deps():
    meta = tomllib.load(open(os.path.join(ROOT, "pyproject.toml"), "rb"))
    assert meta["tool"]["setuptools"]["packages"]["find"]["include"] == ["mcpqos", "mcpqos.*"]
    core = " ".join(meta["project"]["dependencies"])
    for heavy in ("numpy", "scipy", "matplotlib", "simpy", "asyncpg"):
        assert heavy not in core
    scripts = meta["project"]["scripts"]
    assert scripts["mcp-qos"] == scripts["mcpqos"] == "mcpqos.cli.main:main"


def test_gateway_imports_no_research_code():
    """Importing the gateway must not pull in research packages or heavy dependencies."""
    code = ("import sys, mcpqos.dataplane.proxy, mcpqos.control.qpc_controller, mcpqos.cli.main;"
            "bad=[m for m in ('numpy','scipy','matplotlib','simpy','simulator','analysis',"
            "'experiments','load_generator','lab','control.guarded_probe') if m in sys.modules];"
            "print(','.join(bad))")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT,
                         env={**os.environ, "PYTHONPATH": ROOT}, capture_output=True, text=True,
                         timeout=60)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == ""


# ------------------------------------------------------------------------------------- CLI
from mcpqos.cli.main import config_items, main, parse_caps, parse_upstream_specs  # noqa: E402


def test_upstream_http_urls_are_validated():
    specs = parse_upstream_specs(["http://localhost:9000/mcp"], ["db"], [])
    assert specs == [{"transport": "http", "target": "http://localhost:9000/mcp", "name": "db"}]
    for bad in ("ftp://host/mcp", "localhost:9000/mcp", "http:///mcp", "file:///etc/passwd"):
        with pytest.raises(ValueError):
            parse_upstream_specs([bad], [], [])


def test_upstream_duplicates_and_extra_names_are_rejected():
    with pytest.raises(ValueError, match="twice"):
        parse_upstream_specs(["http://a/mcp", "http://a/mcp"], [], [])
    with pytest.raises(ValueError, match="upstream-name"):
        parse_upstream_specs(["http://a/mcp"], ["x", "y"], [])


def test_stdio_upstream_needs_the_allowlist_and_never_uses_a_shell(monkeypatch):
    monkeypatch.delenv("MCPQOS_STDIO_ALLOWLIST", raising=False)
    with pytest.raises(ValueError, match="disabled"):
        parse_upstream_specs([], [], ["npx -y some-server"])
    monkeypatch.setenv("MCPQOS_STDIO_ALLOWLIST", "npx")
    with pytest.raises(ValueError, match="not in MCPQOS_STDIO_ALLOWLIST"):
        parse_upstream_specs([], [], ["bash -c 'id'"])
    spec = parse_upstream_specs([], [], ["npx -y some-server; rm -rf /"])[0]
    # Split into argv: the ';' is an argument to npx, not a shell separator.
    assert spec["argv"] == ["npx", "-y", "some-server;", "rm", "-rf", "/"]


def test_caps_are_validated():
    assert parse_caps(["postgres=8", " fs = 32"]) == {"postgres": 8, "fs": 32}
    for bad in ("postgres", "postgres=0", "=4", "postgres=-1", "postgres=x"):
        with pytest.raises(ValueError):
            parse_caps([bad])


def test_serve_rejects_bad_options_before_starting_anything(capsys):
    assert main(["serve", "--upstream", "ftp://x"]) == 2
    assert "http(s) URL" in capsys.readouterr().out


def test_config_never_prints_the_admin_token(monkeypatch, capsys):
    monkeypatch.setenv("MCPQOS_ADMIN_TOKEN", "s3cret-value")
    values = dict((k, v) for k, v, _ in config_items())
    assert values["MCPQOS_ADMIN_TOKEN"] == "set"
    assert main(["config", "--json"]) == 0
    assert "s3cret-value" not in capsys.readouterr().out


def test_status_reports_a_missing_gateway(capsys):
    assert main(["status", "--url", "http://127.0.0.1:9"]) == 1
    assert "no gateway" in capsys.readouterr().out
