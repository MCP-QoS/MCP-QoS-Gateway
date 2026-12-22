"""Compatibility alias: `dataplane` moved to `mcpqos.dataplane` in 0.1.0.

Kept in the source repository so experiments, scripts and tests that use the old name keep
working. Not shipped in the wheel. New code should import `mcpqos.dataplane`.
"""
from mcpqos._compat import alias_package

alias_package(__name__)
