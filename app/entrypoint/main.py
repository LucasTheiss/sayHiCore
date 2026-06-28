"""
FastAPI Application — Ponto de entrada do servidor.

Camada: entrypoint
Propósito: Instanciar a aplicação FastAPI, registrar routers,
           configurar middlewares (CORS, logging, exceções globais),
           e gerenciar o ciclo de vida da aplicação (lifespan).
Dependências externas: fastapi, uvicorn, structlog
Regra arquitetural: Ponto de entrada do servidor. Não contém
                    lógica de negócio.

Execução:
    uvicorn app.entrypoint.main:app --host 0.0.0.0 --port 8000 --reload
"""
import os
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.infrastructure.storage.router import storage_router
from app.infrastructure.cache.redis import redis_client

# Configurar structlog para JSON
structlog.configure(
    processors=[
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.dev.ConsoleRenderer()
        if os.getenv("APP_ENV") == "development"
        else structlog.processors.JSONRenderer(),
    ],
    wrapper_class=structlog.make_filtering_bound_logger(
        structlog.get_config().get(  # type: ignore[union-attr]
            "min_level",
            0,
        )
    ),
    context_class=dict,
    logger_factory=structlog.PrintLoggerFactory(),
    cache_logger_on_first_use=True,
)

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):  # type: ignore[no-untyped-def]
    """Gerencia o ciclo de vida da aplicação.

    Startup:
    - Inicializa StorageRouter (conexões de banco)
    - Conecta ao Redis

    Shutdown:
    - Fecha conexões de banco
    - Fecha conexão Redis
    """
    # ── Startup ─────────────────────────────────────────────────
    logger.info("app_starting", env=os.getenv("APP_ENV", "development"))

    await storage_router.initialize()
    await redis_client.connect()

    logger.info("app_started", message="Todos os serviços conectados")

    yield

    # ── Shutdown ────────────────────────────────────────────────
    logger.info("app_shutting_down")

    await storage_router.close()
    await redis_client.close()

    logger.info("app_stopped")


# ── Criar aplicação FastAPI ─────────────────────────────────────
app = FastAPI(
    title="SayHi — Plataforma Multi-Tenant de Chatbot com IA",
    description=(
        "Recebe mensagens de múltiplos canais (WhatsApp, Kommo CRM), "
        "processa com pipelines de atendimento configuráveis por cliente, "
        "e responde de forma assíncrona."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

# ── CORS ────────────────────────────────────────────────────────
cors_origins = os.getenv("CORS_ORIGINS", '["*"]')
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Em produção: restringir
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Exception handler global ───────────────────────────────────
@app.exception_handler(Exception)
async def global_exception_handler(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    """Captura exceções não tratadas e retorna 500 com log estruturado.

    Regra: NUNCA expor detalhes internos de exceção ao cliente.
    """
    logger.error(
        "unhandled_exception",
        path=str(request.url),
        method=request.method,
        error=str(exc),
        error_type=type(exc).__name__,
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
    )


# ── Registrar routers ──────────────────────────────────────────
from app.entrypoint.webhooks.router import router as webhooks_router  # noqa: E402
from app.entrypoint.health.router import router as health_router  # noqa: E402

app.include_router(webhooks_router)
app.include_router(health_router)


# ── Root endpoint ───────────────────────────────────────────────
@app.get("/")
async def root() -> dict:
    """Endpoint raiz — informações básicas da API."""
    return {
        "service": "SayHi",
        "version": "0.1.0",
        "status": "running",
        "docs": "/docs",
    }
