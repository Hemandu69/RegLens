# RegLens API + worker image (one image, two commands). CPU only, no PyTorch: the models run
# through ONNX Runtime, so the API fits a 512 MB free host (Render).
#   docker build -f infra/Dockerfile -t reglens-api .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    HF_HOME=/opt/hf \
    FASTEMBED_CACHE_PATH=/opt/models \
    HF_HUB_DISABLE_SYMLINKS_WARNING=1 \
    DATA_DIR=/app/data

COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv
WORKDIR /app

# Dependencies first (cached until a pyproject or the lock changes). PyTorch is an optional
# extra (MODEL_BACKEND=torch) and is not installed here.
COPY pyproject.toml uv.lock .python-version ./
COPY core/pyproject.toml core/pyproject.toml
COPY api/pyproject.toml api/pyproject.toml
COPY ingest/pyproject.toml ingest/pyproject.toml
COPY eval/pyproject.toml eval/pyproject.toml
RUN uv sync --locked --no-dev --package reglens-api --no-install-workspace

COPY alembic.ini ./
COPY core core
COPY api api
COPY ingest ingest
COPY eval eval
RUN uv sync --locked --no-dev --package reglens-api

# Bake the embedding model in, so a fresh container never downloads it at request time.
RUN /app/.venv/bin/python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5')"

RUN useradd --system --uid 10001 reglens \
    && mkdir -p /app/data /opt/hf \
    && chown -R reglens /app/data /opt/hf /opt/models
USER reglens

ENV PATH="/app/.venv/bin:$PATH"
# Render (and most hosts) say which port to listen on in $PORT; 8000 otherwise.
ENV PORT=8000
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=10s --start-period=60s \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ['PORT'] + '/health', timeout=5)"
# One process: a second would load the models twice. exec so signals reach uvicorn.
CMD ["sh", "-c", "exec uvicorn reglens_api.main:app --host 0.0.0.0 --port ${PORT} --workers 1 --proxy-headers --forwarded-allow-ips '*'"]
