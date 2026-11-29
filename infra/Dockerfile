# RegLens API + worker image (one image, two commands). CPU only.
#   docker build -f infra/Dockerfile -t reglens-api .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    HF_HOME=/opt/hf \
    DATA_DIR=/app/data

COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv
WORKDIR /app

# Dependencies first (cached until a pyproject or the lock changes). torch comes from the
# CPU-only index set in pyproject.toml, not the multi-GB CUDA build.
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
RUN /app/.venv/bin/python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('BAAI/bge-small-en-v1.5')"

RUN useradd --system --uid 10001 reglens \
    && mkdir -p /app/data \
    && chown -R reglens /app/data /opt/hf
USER reglens

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=10s --start-period=60s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=5)"
CMD ["uvicorn", "reglens_api.main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--forwarded-allow-ips", "*"]
