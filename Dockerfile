# MCP-QoS gateway image. Installs the `mcp-qos` CLI and starts the gateway with the bundled
# reference demo server behind it, so the image works on its own.
#
#   docker build -t mcp-qos .
#   docker run --rm -p 127.0.0.1:8010:8010 mcp-qos      # MCP at http://localhost:8010/mcp, console at /ui/
#   docker run --rm -p 127.0.0.1:8010:8010 mcp-qos \
#     mcp-qos serve --host 0.0.0.0 --upstream http://host.docker.internal:9000/mcp   # your own server
#   docker run --rm mcp-qos mcp-qos doctor               # or any other subcommand
FROM python:3.11-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    MCPQOS_PROXY_PORT=8010 \
    MCPQOS_SERVER_PORT=8001 \
    MCPQOS_API_PORT=8002

# Runtime dependencies only (plus asyncpg for the Postgres-backed demo tools); the research
# stack in requirements.txt is not needed to run the gateway.
# Run as an unprivileged user that owns /app, so traces and state can be written. Copying with
# --chown avoids a second full copy of the tree in a chown layer.
RUN useradd --create-home --uid 10001 mcpqos && chown mcpqos:mcpqos /app
COPY --chown=mcpqos:mcpqos . .
RUN pip install --no-cache-dir ".[postgres]" && rm -rf build *.egg-info
USER mcpqos

EXPOSE 8010
HEALTHCHECK --interval=15s --timeout=3s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8010/healthz').status==200 else 1)" || exit 1

CMD ["mcp-qos", "serve", "--host", "0.0.0.0", "--demo"]
