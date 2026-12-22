FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 mcpqos && chown -R mcpqos:mcpqos /app
USER mcpqos
# Override command in docker-compose (proxy vs server).
CMD ["uvicorn", "mcpqos.dataplane.proxy:app", "--host", "0.0.0.0", "--port", "8010"]
