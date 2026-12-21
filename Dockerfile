# MCP-QoS runtime image. Installs the `mcpqos` CLI; default command runs the full runtime
# (reference MCP server + payload-semantic proxy + QoS Placement Controller) in one container.
#
#   docker build -t mcp-qos .
#   docker run --rm -p 127.0.0.1:8010:8010 mcp-qos  # MCP endpoint at http://localhost:8010/mcp
#   docker run --rm mcp-qos mcpqos doctor           # or any other subcommand
FROM python:3.11-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    MCPQOS_PROXY_PORT=8010 \
    MCPQOS_SERVER_PORT=8001 \
    MCPQOS_API_PORT=8002

COPY requirements.txt pyproject.toml README.md ./
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN pip install --no-cache-dir -e . || true
# Run as an unprivileged user; it owns /app so traces and results can be written.
RUN useradd --create-home --uid 10001 mcpqos && chown -R mcpqos:mcpqos /app
USER mcpqos

EXPOSE 8010
HEALTHCHECK --interval=15s --timeout=3s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8010/healthz').status==200 else 1)" || exit 1

CMD ["mcpqos", "serve", "--host", "0.0.0.0"]
