"""The version in server.json (MCP Registry) must match the package version."""
from __future__ import annotations

import json
from pathlib import Path

import mcpqos

ROOT = Path(__file__).resolve().parents[1]


def test_server_json_version_matches_package():
    data = json.loads((ROOT / "server.json").read_text())
    assert data["version"] == mcpqos.__version__
    assert [p["version"] for p in data["packages"]] == [mcpqos.__version__]


def test_server_json_launches_the_gateway():
    pkg = json.loads((ROOT / "server.json").read_text())["packages"][0]
    assert pkg["identifier"] == "mcp-qos"
    assert {"type": "positional", "value": "serve"} in pkg.get("packageArguments", [])
