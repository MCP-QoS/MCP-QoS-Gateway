"""MCP-QoS: a Quality-of-Service gateway for multi-agent MCP systems.

The installable product lives under this package:

    mcpqos.dataplane    gateway: proxy, classifier, fair queue, admission gates, upstreams
    mcpqos.control      the supported controller (QPC) and its estimator, optimizer and model
    mcpqos.trust        tool scanning, per-call risk, rug-pull pinning, policy
    mcpqos.mcp_servers  the reference (demo) MCP server
    mcpqos.cli          the `mcp-qos` / `mcpqos` command

Research tooling (simulator, analysis, experiments, load generator, Research Lab) stays in the
source repository and is not part of the installed package. See
docs/architecture/ADR-001-product-research-separation.md.
"""
__version__ = "0.0.2.dev0"
