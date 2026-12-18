# Hugging Face Space (Docker SDK, free CPU: 2 vCPU / 16 GB RAM). Layout mirrors the repo so relative paths hold:
#   /app/backend  the FastAPI app + worker      /app/data/prod_index  the compact retrieval bundle
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    FASTEMBED_CACHE_PATH=/app/.cache/fastembed HF_HOME=/app/.cache/hf PATH="/app/backend/.venv/bin:$PATH"

RUN apt-get update && apt-get install -y --no-install-recommends bash curl && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir uv \
    && useradd -m -u 1000 user && mkdir -p /app && chown user /app
USER user
WORKDIR /app/backend

# dependencies first so code changes do not invalidate this layer
COPY --chown=user backend/pyproject.toml backend/uv.lock backend/.python-version ./
RUN uv sync --frozen --no-dev

# bake the two ONNX models into the image: no download on cold start
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5'); \
from fastembed.rerank.cross_encoder import TextCrossEncoder; TextCrossEncoder('Xenova/ms-marco-MiniLM-L-6-v2')"

COPY --chown=user backend/ ./
COPY --chown=user data/prod_index /app/data/prod_index
COPY --chown=user deploy/space/start.sh /app/start.sh

EXPOSE 7860
CMD ["bash", "/app/start.sh"]
