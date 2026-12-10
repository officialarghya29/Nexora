FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN groupadd --system nexora \
    && useradd --system --gid nexora --no-create-home nexora

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY config ./config
COPY pyproject.toml ./

RUN mkdir -p /app/data/output && chown -R nexora:nexora /app
USER nexora

ENV DATABASE_URL=sqlite:////app/data/nexora.db \
    OUTPUT_DIR=/app/data/output \
    SOURCES_FILE=/app/config/sources.json

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
