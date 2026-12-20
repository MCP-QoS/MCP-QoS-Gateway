"""Gradient limiter cap payload (docs/21 Amendment 2, A1).

The original payload was ``{backend: cap, "external_api": 8}``; with ``backend == "external_api"`` the
duplicate key collapsed it to ``{"external_api": 8}`` and pinned the cap. The fix must leave every
other backend's payload byte-identical.
"""
from __future__ import annotations

from experiments.adaptive_limiter import _caps


def test_external_api_is_not_pinned():
    assert _caps("external_api", 17) == {"external_api": 17}


def test_postgres_payload_is_unchanged():
    assert _caps("postgres", 5) == {"postgres": 5, "external_api": 8}
    assert list(_caps("postgres", 5)) == ["postgres", "external_api"]    # key order too


def test_original_expression_for_other_backends():
    for backend in ("postgres", "fs", "unknown"):
        assert _caps(backend, 9) == {backend: 9, "external_api": 8}
