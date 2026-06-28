"""
Health Router — Endpoint de health check.

Camada: entrypoint
Propósito: Endpoint GET /health para health checks de infraestrutura
           (load balancer, monitoramento, Fly.io/Railway).
Dependências externas: fastapi
"""
from fastapi import APIRouter, Depends

from app.entrypoint.dependencies import get_redis
from app.infrastructure.cache.redis import RedisClient

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
async def health_check(
    redis: RedisClient = Depends(get_redis),
) -> dict:
    """Health check endpoint.

    Verifica:
    - Aplicação rodando (implícito se responde)
    - Conectividade Redis

    Returns:
        Dict com status geral e detalhamento por componente.
    """
    redis_ok = await redis.ping()

    status = "healthy" if redis_ok else "degraded"

    return {
        "status": status,
        "components": {
            "api": "healthy",
            "redis": "healthy" if redis_ok else "unhealthy",
        },
    }
