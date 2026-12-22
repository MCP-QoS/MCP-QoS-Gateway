"""Compatibility alias: `mcp_servers` moved to `mcpqos.mcp_servers` in 0.1.0.

Kept in the source repository so experiments, scripts and tests that use the old name keep
working. Not shipped in the wheel. New code should import `mcpqos.mcp_servers`.
"""
from mcpqos._compat import alias_package

alias_package(__name__)
