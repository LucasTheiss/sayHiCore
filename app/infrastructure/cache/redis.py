"""
Redis Client — Cache, sessões e deduplicação.

Camada: infrastructure
Propósito: Cliente Redis (Upstash) responsável por:
           - Sessões conversacionais com TTL configurável
           - Deduplicação de mensagens (TTL 24h)
           - Cache de resolução webhook_sources → tenant_id (TTL 5 min)
           - Broker Celery (configurado separadamente em application/celery.py)
Dependências externas: redis (redis-py com asyncio)
Regra arquitetural: O Redis é cache de contexto ativo. A fonte de verdade
                    é sempre o PostgreSQL.

Exemplo de uso:
    client = RedisClient()
    await client.connect()
    tenant_id = await client.resolve_webhook_source("iatemarinesdr")
"""
import json
import os
import uuid

import redis.asyncio as aioredis


# TTL constants
WEBHOOK_SOURCE_TTL = 300     # 5 minutos
DEDUP_TTL = 86400            # 24 horas
DEFAULT_SESSION_TTL = 1800   # 30 minutos


class RedisClient:
    """Cliente Redis async para cache, sessões e deduplicação.

    Todas as operações usam prefixos de chave para evitar colisão:
    - webhook_source:{source_key} → tenant_id
    - dedup:{message_id} → "1"
    - session:{session_id} → JSON do histórico
    """

    def __init__(self) -> None:
        self._client: aioredis.Redis | None = None

    def _get_redis_url(self) -> str:
        """Obtém a URL Redis via variável de ambiente."""
        url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
        return url

    async def connect(self) -> None:
        """Conecta ao Redis.

        Deve ser chamado no startup da aplicação (lifespan).
        """
        if self._client is None:
            self._client = aioredis.from_url(
                self._get_redis_url(),
                decode_responses=True,
            )

    async def close(self) -> None:
        """Fecha a conexão Redis.

        Deve ser chamado no shutdown da aplicação (lifespan).
        """
        if self._client is not None:
            await self._client.close()
            self._client = None

    @property
    def client(self) -> aioredis.Redis:
        """Retorna o cliente Redis. Levanta erro se não conectado."""
        if self._client is None:
            raise RuntimeError(
                "RedisClient não conectado. Chame connect() no startup."
            )
        return self._client

    # ─── Resolução de Webhook Source ───────────────────────────────

    async def resolve_webhook_source(self, source_key: str) -> str | None:
        """Busca tenant_id pelo source_key no cache Redis.

        Args:
            source_key: Identificador da instância (ex: instanceName da Evolution)

        Returns:
            tenant_id como string se encontrado no cache, None para cache miss.

        Regra: TTL de 5 minutos. Atualizações propagam em até 5 min.
        """
        key = f"webhook_source:{source_key}"
        return await self.client.get(key)

    async def cache_webhook_source(
        self,
        source_key: str,
        tenant_id: uuid.UUID,
    ) -> None:
        """Armazena resolução source_key → tenant_id no cache.

        Args:
            source_key: Identificador da instância
            tenant_id: UUID do tenant resolvido

        TTL: 5 minutos (WEBHOOK_SOURCE_TTL)
        """
        key = f"webhook_source:{source_key}"
        await self.client.set(key, str(tenant_id), ex=WEBHOOK_SOURCE_TTL)

    # ─── Deduplicação ─────────────────────────────────────────────

    async def check_deduplication(self, message_id: str) -> bool:
        """Verifica se uma mensagem já foi processada (deduplicação).

        Args:
            message_id: ID único da mensagem no provedor de origem.

        Returns:
            True se a mensagem JÁ FOI processada (é duplicata).
            False se é nova (deve ser processada).

        Regra: Usa SET NX (set if not exists) com TTL 24h.
               Se o SET retornar False, a chave já existia = duplicata.
        """
        key = f"dedup:{message_id}"
        # SET NX retorna True se a chave foi criada (nova mensagem)
        was_set = await self.client.set(key, "1", nx=True, ex=DEDUP_TTL)
        return not was_set  # Se não foi setada, é duplicata

    async def mark_processed(self, message_id: str) -> None:
        """Marca uma mensagem como processada para deduplicação.

        Redundante se check_deduplication já foi chamado com sucesso,
        mas garante idempotência caso o fluxo mude.
        """
        key = f"dedup:{message_id}"
        await self.client.set(key, "1", ex=DEDUP_TTL)

    # ─── Sessão Conversacional ────────────────────────────────────

    async def get_session(self, session_id: str) -> dict | None:
        """Recupera sessão conversacional ativa do cache.

        Args:
            session_id: hash(tenant_id + sender_id + channel)

        Returns:
            Dict com o histórico da sessão, ou None se expirada/inexistente.
        """
        key = f"session:{session_id}"
        data = await self.client.get(key)
        if data is None:
            return None
        return json.loads(data)

    async def set_session(
        self,
        session_id: str,
        session_data: dict,
        ttl_seconds: int = DEFAULT_SESSION_TTL,
    ) -> None:
        """Armazena/atualiza sessão conversacional no cache.

        Args:
            session_id: hash(tenant_id + sender_id + channel)
            session_data: Dict com o histórico e contexto da sessão
            ttl_seconds: TTL em segundos (default: 30 min, configurável por tenant)
        """
        key = f"session:{session_id}"
        await self.client.set(
            key,
            json.dumps(session_data, default=str),
            ex=ttl_seconds,
        )

    async def delete_session(self, session_id: str) -> None:
        """Remove sessão conversacional do cache.

        Usado quando a sessão é encerrada explicitamente.
        """
        key = f"session:{session_id}"
        await self.client.delete(key)

    # ─── Health Check ─────────────────────────────────────────────

    async def ping(self) -> bool:
        """Verifica conectividade com o Redis.

        Returns:
            True se o Redis está acessível.
        """
        try:
            return await self.client.ping()
        except Exception:
            return False


# Singleton global — instanciado no lifespan da aplicação
redis_client = RedisClient()
