"""Aplicação FastAPI da interface React."""

from __future__ import annotations

import time
from collections import deque
from threading import Lock

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from synthetic_br_profiles_gan.api.errors import register_exception_handlers
from synthetic_br_profiles_gan.api.jobs import GenerationJobManager
from synthetic_br_profiles_gan.api.routers import columns, generations, governance, health, models
from synthetic_br_profiles_gan.api.settings import ApiSettings, load_api_settings


class _SlidingWindowRateLimiter:
    """Limitador simples em memória para proteger POST /api/generations em instância única."""

    def __init__(self, max_requests: int, window_seconds: float = 60.0):
        self.max_requests = max(0, int(max_requests))
        self.window_seconds = float(window_seconds)
        self._buckets: dict[str, deque[float]] = {}
        self._lock = Lock()

    def allow(self, key: str) -> tuple[bool, int]:
        if self.max_requests <= 0:
            return True, 0
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._buckets.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - bucket[0])) + 1)
                return False, retry_after
            bucket.append(now)
            # Evita crescimento ilimitado de chaves inativas em memória.
            if len(self._buckets) > 2048:
                stale = [item for item, times in self._buckets.items() if not times or times[-1] <= cutoff]
                for item in stale:
                    self._buckets.pop(item, None)
        return True, 0


def create_app(settings: ApiSettings | None = None, job_manager: GenerationJobManager | None = None) -> FastAPI:
    """Cria a aplicação HTTP com dependências injetáveis para testes."""
    resolved_settings = settings or load_api_settings()
    app = FastAPI(
        title=resolved_settings.title,
        version="0.1.0",
        docs_url="/api/docs" if resolved_settings.enable_docs else None,
        redoc_url="/api/redoc" if resolved_settings.enable_docs else None,
        openapi_url="/api/openapi.json" if resolved_settings.enable_docs else None,
    )
    app.state.settings = resolved_settings
    app.state.job_manager = job_manager or GenerationJobManager(resolved_settings)
    generation_limiter = _SlidingWindowRateLimiter(resolved_settings.generation_rate_limit_per_minute)

    @app.middleware("http")
    async def security_and_limits_middleware(request: Request, call_next):
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > resolved_settings.max_request_body_bytes:
                    return JSONResponse(
                        status_code=getattr(status, "HTTP_413_CONTENT_TOO_LARGE", 413),
                        content={
                            "error": {
                                "code": "payload_too_large",
                                "message": "O corpo da solicitação excede o limite operacional configurado.",
                            }
                        },
                    )
            except ValueError:
                pass

        if request.method == "POST" and request.url.path == "/api/generations":
            client_key = _client_rate_limit_key(request)
            allowed, retry_after = generation_limiter.allow(client_key)
            if not allowed:
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    headers={"Retry-After": str(retry_after)},
                    content={
                        "error": {
                            "code": "rate_limit_exceeded",
                            "message": "Limite temporário de solicitações de geração atingido. Aguarde antes de tentar novamente.",
                        }
                    },
                )

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if request.url.path.startswith("/api/generations"):
            response.headers["Cache-Control"] = "no-store"
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(resolved_settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-UI-Session-ID"],
    )
    app.include_router(health.router, prefix="/api")
    app.include_router(columns.router, prefix="/api")
    app.include_router(models.router, prefix="/api")
    app.include_router(governance.router, prefix="/api")
    app.include_router(generations.router, prefix="/api")
    register_exception_handlers(app)
    return app


def _client_rate_limit_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").strip()
    if forwarded:
        first_hop = forwarded.split(",")[0].strip()
        if first_hop:
            return first_hop
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


app = create_app()
