"""
Storage — PostgreSQL Operacional (Railway).

Camada: infrastructure
Propósito: Gerenciar connection pool async com o PostgreSQL operacional.
           Armazena: mensagens brutas recebidas (message_queue),
           NormalizedMessage, status de processamento.
Dependências externas: sqlalchemy, asyncpg
Regra arquitetural: Sem joins com banco principal. Sem FK para tenants.
                    Acesso deve passar por aqui via StorageRouter.
"""
import os

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

# Engine singleton
_operational_engine: AsyncEngine | None = None
_operational_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_operational_database_url() -> str:
    """Obtém a URL de conexão do banco operacional via variável de ambiente."""
    url = os.getenv("DATABASE_URL_OPERATIONAL", "")
    if not url:
        raise RuntimeError(
            "DATABASE_URL_OPERATIONAL não configurada. "
            "Verifique o arquivo .env ou variáveis de ambiente."
        )
    return url


def create_operational_engine() -> AsyncEngine:
    """Cria o engine async para o PostgreSQL operacional.

    Pool configurado para volume alto de mensagens brutas:
    - pool_size=5: conexões base
    - max_overflow=10: mais overflow pois recebe alto volume de writes
    """
    global _operational_engine
    if _operational_engine is None:
        _operational_engine = create_async_engine(
            get_operational_database_url(),
            pool_size=5,
            max_overflow=10,
            pool_pre_ping=True,
            echo=os.getenv("APP_DEBUG", "false").lower() == "true",
        )
    return _operational_engine


def get_operational_session_factory() -> async_sessionmaker[AsyncSession]:
    """Retorna a factory de sessões do banco operacional."""
    global _operational_session_factory
    if _operational_session_factory is None:
        engine = create_operational_engine()
        _operational_session_factory = async_sessionmaker(
            engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _operational_session_factory


async def get_operational_session() -> AsyncSession:
    """Gera uma sessão async do banco operacional.

    Uso como dependency injection no FastAPI:
        async def endpoint(session = Depends(get_operational_session)):
            ...
    """
    factory = get_operational_session_factory()
    async with factory() as session:
        yield session  # type: ignore[misc]


async def close_operational_engine() -> None:
    """Fecha o engine operacional e libera conexões.

    Deve ser chamado no shutdown da aplicação (lifespan).
    """
    global _operational_engine, _operational_session_factory
    if _operational_engine is not None:
        await _operational_engine.dispose()
        _operational_engine = None
        _operational_session_factory = None
