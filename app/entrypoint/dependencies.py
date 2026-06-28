"""
Dependencies — Injeção de dependência do FastAPI.

Camada: entrypoint
Propósito: Funções de injeção de dependência (Depends) que fornecem
           instâncias de StorageRouter, clientes Redis e sessões de banco
           para os routers.
Dependências externas: fastapi, sqlalchemy
Regra arquitetural: Único ponto de criação de dependências compartilhadas
                    para endpoints HTTP.

Exemplo de uso:
    @router.post("/webhooks/{provider}")
    async def endpoint(
        primary_db: AsyncSession = Depends(get_primary_db),
        redis: RedisClient = Depends(get_redis),
    ):
        ...
"""
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.cache.redis import redis_client, RedisClient
from app.infrastructure.storage.router import storage_router, StorageRouter


async def get_storage_router() -> StorageRouter:
    """Retorna a instância global do StorageRouter."""
    return storage_router


async def get_redis() -> RedisClient:
    """Retorna a instância global do RedisClient."""
    return redis_client


async def get_primary_db() -> AsyncSession:  # type: ignore[misc]
    """Gera uma sessão async do banco principal.

    Uso: queries de tenants, webhook_sources, chats, chat_messages,
         dados_cliente, documents, biblioteca_respostas.
    """
    async with storage_router.get_primary_session() as session:
        yield session


async def get_operational_db() -> AsyncSession:  # type: ignore[misc]
    """Gera uma sessão async do banco operacional.

    Uso: queries de message_queue (mensagens brutas, status).
    """
    async with storage_router.get_operational_session() as session:
        yield session
