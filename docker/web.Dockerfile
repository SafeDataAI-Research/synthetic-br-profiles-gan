# syntax=docker/dockerfile:1.7
FROM node:22-alpine AS builder

WORKDIR /app/frontend

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./

# Mesma origem em produção: chamadas /api/* são encaminhadas internamente pelo Nginx
ARG VITE_API_BASE_URL=""
ENV VITE_API_BASE_URL="${VITE_API_BASE_URL}"

RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine

ARG APP_VERSION="0.2.0"

LABEL org.opencontainers.image.title="SafeDataAI Web (synthetic-br-profiles-gan)" \
      org.opencontainers.image.description="React + TypeScript + Vite SPA served by Nginx with internal /api proxy." \
      org.opencontainers.image.source="https://github.com/SafeDataAI-Research/synthetic-br-profiles-gan" \
      org.opencontainers.image.version="${APP_VERSION}"

ENV API_UPSTREAM=http://api:8000 \
    NGINX_ENVSUBST_FILTER=API_UPSTREAM

COPY --from=builder /app/frontend/dist /usr/share/nginx/html
COPY docker/nginx/default.conf.template /etc/nginx/templates/default.conf.template

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget -qO- http://127.0.0.1:8080/healthz >/dev/null 2>&1 || exit 1
