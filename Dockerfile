FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY apps ./apps
COPY packages ./packages
COPY services ./services
COPY config ./config
COPY scripts ./scripts
COPY data ./data
COPY migrations ./migrations
COPY eval ./eval
COPY security ./security

RUN pip install --no-cache-dir -U pip setuptools wheel \
 && pip install --no-cache-dir -e ".[dev]"

ENV PYTHONUNBUFFERED=1
EXPOSE 8080

CMD ["sh", "-c", "python -m services.ingestion.app.pipeline && uvicorn apps.api.app.main:app --host 0.0.0.0 --port 8080"]
