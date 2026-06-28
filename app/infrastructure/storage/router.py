"""
StorageRouter — Único ponto de troca de banco.

Camada: infrastructure
Propósito: Implementa o Strategy Pattern por tipo de operação.
           Único lugar no código que sabe qual banco físico armazena
           cada tipo de dado.
Dependências externas: sqlalchemy
Regra arquitetural: Para consolidar bancos no futuro, basta atualizar
                    as strings de conexão aqui. Zero alteração no
                    restante do código.

Exemplo de uso:
    router = StorageRouter()
    async with router.get_primary_session() as session:
        tenant = await session.get(Tenant, tenant_id)
"""
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.infrastructure.storage.primary import (
    get_primary_session_factory,
    create_primary_engine,
    close_primary_engine,
)
from app.infrastructure.storage.operational import (
    get_operational_session_factory,
    create_operational_engine,
    close_operational_engine,
)


class StorageRouter:
    """Roteador de storage — Strategy Pattern por tipo de dado.

    Métodos:
    - get_primary_session(): config, histórico, auditoria, dados_cliente
    - get_operational_session(): mensagens brutas, status de processamento
    - get_logs(): eventos, métricas, analytics (MongoDB — futuro)

    Consolidação futura:
    1. Provisionar banco unificado
    2. Migrar dados
    3. Atualizar strings de conexão no .env
    4. Zero alteração no restante do código
    """

    def __init__(self) -> None:
        self._primary_factory: async_sessionmaker[AsyncSession] | None = None
        self._operational_factory: async_sessionmaker[AsyncSession] | None = None

    async def initialize(self) -> None:
        """Inicializa os engines de banco.

        Deve ser chamado no startup da aplicação (lifespan).
        """
        create_primary_engine()
        create_operational_engine()
        self._primary_factory = get_primary_session_factory()
        self._operational_factory = get_operational_session_factory()

    def get_primary_session(self) -> AsyncSession:
        """Retorna sessão do banco principal.

        Uso para: tenants, configuração JSONB, histórico de conversas,
                  auditoria, dados_cliente, documents, biblioteca_respostas.
        """
        if self._primary_factory is None:
            self._primary_factory = get_primary_session_factory()
        return self._primary_factory()

    def get_operational_session(self) -> AsyncSession:
        """Retorna sessão do banco operacional.

        Uso para: message_queue (mensagens brutas, status de processamento).
        """
        if self._operational_factory is None:
            self._operational_factory = get_operational_session_factory()
        return self._operational_factory()

    def get_logs(self):  # type: ignore[no-untyped-def]
        """Retorna cliente de logs (MongoDB Atlas / Firestore).

        Uso para: logs estruturados, eventos, métricas, analytics.

        TODO: Implementar quando MongoDB for configurado.
              Por enquanto, logs vão para stdout via structlog.
        """
        raise NotImplementedError(
            "MongoDB client não implementado ainda. "
            "Logs são emitidos via structlog para stdout."
        )

    async def close(self) -> None:
        """Fecha todas as conexões de banco.

        Deve ser chamado no shutdown da aplicação (lifespan).
        """
        await close_primary_engine()
        await close_operational_engine()


# Singleton global — instanciado no lifespan da aplicação
storage_router = StorageRouter()
