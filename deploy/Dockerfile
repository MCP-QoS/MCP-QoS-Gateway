FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PYTHONUNBUFFERED=1
# Override command in docker-compose (proxy vs server).
CMD ["uvicorn", "dataplane.proxy:app", "--host", "0.0.0.0", "--port", "8010"]
