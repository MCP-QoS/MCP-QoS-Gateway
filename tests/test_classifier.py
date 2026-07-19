"""Unit tests for dataplane.classifier — payload-semantic classification (CN2/CN4)."""
from __future__ import annotations

import hashlib
import json

from dataplane.classifier import Classification, classify, EFFECT, COST, BACKEND, VALID_TIERS


# ── helpers ───────────────────────────────────────────────────────────────────

def _call(tool: str, args: dict | None = None, tier: str | None = None) -> tuple[dict, dict]:
    headers = {"X-Agent-Tier": tier} if tier else {}
    body = {"params": {"name": tool, "arguments": args or {}}}
    return headers, body


# ── tier classification ───────────────────────────────────────────────────────

class TestTierClassification:
    def test_explicit_interactive(self):
        h, b = _call("file_read", tier="interactive")
        c = classify(h, b)
        assert c.tier == "interactive"

    def test_explicit_batch(self):
        h, b = _call("file_read", tier="batch")
        c = classify(h, b)
        assert c.tier == "batch"

    def test_explicit_background(self):
        h, b = _call("file_read", tier="background")
        c = classify(h, b)
        assert c.tier == "background"

    def test_missing_tier_defaults_interactive(self):
        h, b = _call("file_read")
        c = classify(h, b)
        assert c.tier == "interactive"

    def test_invalid_tier_falls_back_interactive(self):
        h, b = _call("file_read", tier="turbo")
        c = classify(h, b)
        assert c.tier == "interactive"

    def test_case_insensitive_tier(self):
        h, b = _call("file_read", tier="BATCH")
        c = classify(h, b)
        assert c.tier == "batch"

    def test_lowercase_header_key(self):
        headers = {"x-agent-tier": "background"}
        body = {"params": {"name": "file_read", "arguments": {}}}
        c = classify(headers, body)
        assert c.tier == "background"


# ── tool → cost / effect / backend mapping ────────────────────────────────────

class TestToolMapping:
    def test_file_read_is_read_fs(self):
        h, b = _call("file_read")
        c = classify(h, b)
        assert c.effect_class == "READ"
        assert c.backend_id == "fs"
        assert c.cost_class == "S"

    def test_db_query_simple(self):
        h, b = _call("db_query_simple")
        c = classify(h, b)
        assert c.effect_class == "READ"
        assert c.backend_id == "postgres"
        assert c.cost_class == "M"

    def test_db_query_complex(self):
        h, b = _call("db_query_complex")
        c = classify(h, b)
        assert c.effect_class == "READ"
        assert c.backend_id == "postgres"
        assert c.cost_class == "L"

    def test_slow_api(self):
        h, b = _call("slow_api")
        c = classify(h, b)
        assert c.effect_class == "EXTERNAL"
        assert c.backend_id == "external_api"
        assert c.cost_class == "L"

    def test_write_record(self):
        h, b = _call("write_record")
        c = classify(h, b)
        assert c.effect_class == "WRITE"
        assert c.backend_id == "postgres"
        assert c.cost_class == "M"

    def test_unknown_tool_defaults(self):
        h, b = _call("some_new_tool")
        c = classify(h, b)
        assert c.effect_class == "READ"    # default EFFECT
        assert c.backend_id == "unknown"   # default BACKEND
        assert c.cost_class == "M"         # default COST


# ── real MCP server tools (E11) ──────────────────────────────────────────────

class TestRealMCPServerTools:
    def test_read_file(self):
        h, b = _call("read_file")
        c = classify(h, b)
        assert c.effect_class == "READ"
        assert c.backend_id == "fs"
        assert c.cost_class == "S"

    def test_write_file(self):
        h, b = _call("write_file")
        c = classify(h, b)
        assert c.effect_class == "WRITE"
        assert c.backend_id == "fs"

    def test_query_postgres(self):
        h, b = _call("query", {"sql": "SELECT 1"})
        c = classify(h, b)
        assert c.effect_class == "READ"
        assert c.backend_id == "postgres"
        assert c.cost_class == "L"

    def test_list_directory(self):
        h, b = _call("list_directory")
        c = classify(h, b)
        assert c.effect_class == "READ"
        assert c.backend_id == "fs"
        assert c.cost_class == "S"


# ── dedup key ─────────────────────────────────────────────────────────────────

class TestDedupKey:
    def test_read_gets_dedup_key(self):
        h, b = _call("file_read", {"path": "/foo"})
        c = classify(h, b)
        assert c.dedup_key is not None
        assert len(c.dedup_key) == 16  # SHA1 truncated to 16 hex chars

    def test_write_has_no_dedup_key(self):
        h, b = _call("write_record", {"data": "x"})
        c = classify(h, b)
        assert c.dedup_key is None

    def test_same_args_same_key(self):
        h1, b1 = _call("file_read", {"path": "/foo"})
        h2, b2 = _call("file_read", {"path": "/foo"})
        assert classify(h1, b1).dedup_key == classify(h2, b2).dedup_key

    def test_different_args_different_key(self):
        h1, b1 = _call("file_read", {"path": "/foo"})
        h2, b2 = _call("file_read", {"path": "/bar"})
        assert classify(h1, b1).dedup_key != classify(h2, b2).dedup_key

    def test_dedup_key_is_deterministic(self):
        h, b = _call("file_read", {"path": "/x"})
        c1 = classify(h, b)
        c2 = classify(h, b)
        assert c1.dedup_key == c2.dedup_key

    def test_dedup_key_format(self):
        h, b = _call("file_read", {"path": "/test"})
        c = classify(h, b)
        # should be 16-char hex string
        assert all(ch in "0123456789abcdef" for ch in c.dedup_key)


# ── Classification dataclass ──────────────────────────────────────────────────

class TestClassificationDataclass:
    def test_frozen(self):
        h, b = _call("file_read")
        c = classify(h, b)
        try:
            c.tier = "batch"
            assert False, "should be frozen"
        except AttributeError:
            pass

    def test_tool_field(self):
        h, b = _call("slow_api")
        c = classify(h, b)
        assert c.tool == "slow_api"

    def test_all_fields_populated(self):
        h, b = _call("db_query_complex", {"sql": "SELECT *"})
        c = classify(h, b)
        assert c.tier is not None
        assert c.cost_class is not None
        assert c.effect_class is not None
        assert c.backend_id is not None
        assert c.tool is not None


# ── completeness checks ──────────────────────────────────────────────────────

class TestCompleteness:
    def test_all_effect_tools_have_cost(self):
        for tool in EFFECT:
            assert tool in COST, f"{tool} in EFFECT but not in COST"

    def test_all_effect_tools_have_backend(self):
        for tool in EFFECT:
            assert tool in BACKEND, f"{tool} in EFFECT but not in BACKEND"

    def test_all_tiers_valid(self):
        assert VALID_TIERS == {"interactive", "batch", "background"}
