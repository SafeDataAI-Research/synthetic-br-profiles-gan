# syntax=docker/dockerfile:1.7
FROM python:3.12-slim-bookworm

ARG PYTHON_EXTRAS="api"
ARG APP_VERSION="0.2.0"

LABEL org.opencontainers.image.title="SafeDataAI API (synthetic-br-profiles-gan)" \
      org.opencontainers.image.description="FastAPI backend for Brazilian synthetic profile generation and governance." \
      org.opencontainers.image.source="https://github.com/SafeDataAI-Research/synthetic-br-profiles-gan" \
      org.opencontainers.image.version="${APP_VERSION}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    API_HOST=0.0.0.0 \
    API_PORT=8000 \
    UVICORN_LOG_LEVEL=info \
    UVICORN_FORWARDED_ALLOW_IPS=127.0.0.1 \
    SYNTHETIC_BR_PROFILES_GAN_API_CONFIG=/app/configs/api.yaml \
    SYNTHETIC_BR_PROFILES_GAN_ENABLE_DOCS=false

WORKDIR /app

# Cria usuário não privilegiado e estrutura de diretórios de artefatos
RUN addgroup --system --gid 10001 appgroup \
    && adduser --system --uid 10001 --ingroup appgroup --no-create-home appuser \
    && mkdir -p /app/artifacts/models /app/artifacts/web_sessions /app/artifacts/web_audit \
    && chown -R appuser:appgroup /app

# Instala apenas as dependências operacionais da API (sem backends neurais pesados por padrão)
COPY pyproject.toml README.md ./
COPY src ./src
COPY configs/api.yaml ./configs/api.yaml
COPY scripts/cleanup_web_sessions.py ./scripts/cleanup_web_sessions.py

RUN python -m pip install --upgrade pip \
    && python -m pip install ".[${PYTHON_EXTRAS}]" \
    && chown -R appuser:appgroup /app

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; port = os.getenv('API_PORT', '8000'); resp = urllib.request.urlopen(f'http://127.0.0.1:{port}/api/health', timeout=3); assert resp.status == 200"

# IMPORTANTE: manter estritamente --workers 1 porque GenerationJobManager usa estado em memória.
CMD ["sh", "-c", "exec python -m uvicorn synthetic_br_profiles_gan.api.app:app --host \"${API_HOST}\" --port \"${API_PORT}\" --workers 1 --log-level \"${UVICORN_LOG_LEVEL}\" --proxy-headers --forwarded-allow-ips \"${UVICORN_FORWARDED_ALLOW_IPS}\""]
