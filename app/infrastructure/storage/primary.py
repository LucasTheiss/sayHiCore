"""
Storage — PostgreSQL Principal (Neon / Supabase).

Camada: infrastructure
Propósito: Gerenciar connection pool async com o PostgreSQL principal.
           Armazena: tenants, configuração JSONB, histórico de conversas,
           auditoria, dados_cliente.
Dependências externas: sqlalchemy, asyncpg
Regra arquitetural: Acesso ao banco principal deve passar por aqui
                    via StorageRouter.
"""
import os

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

# Engine singleton — criado uma vez na inicialização
_primary_engine: AsyncEngine | None = None
_primary_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_primary_database_url() -> str:
    """Obtém a URL de conexão do banco principal via variável de ambiente."""
    url = os.getenv("DATABASE_URL_PRIMARY", "")
    if not url:
        raise RuntimeError(
            "DATABASE_URL_PRIMARY não configurada. "
            "Verifique o arquivo .env ou variáveis de ambiente."
        )
    return url


def create_primary_engine() -> AsyncEngine:
    """Cria o engine async para o PostgreSQL principal.

    Configurações de pool otimizadas para free tier (conexões limitadas):
    - pool_size=5: conexões base no pool
    - max_overflow=5: conexões adicionais em pico
    - pool_pre_ping=True: verifica conexão antes de usar (evita stale connections)
    """
    global _primary_engine
    if _primary_engine is None:
        _primary_engine = create_async_engine(
            get_primary_database_url(),
            pool_size=5,
            max_overflow=5,
            pool_pre_ping=True,
            echo=os.getenv("APP_DEBUG", "false").lower() == "true",
        )
    return _primary_engine


def get_primary_session_factory() -> async_sessionmaker[AsyncSession]:
    """Retorna a factory de sessões do banco principal.

    Uso:
        factory = get_primary_session_factory()
        async with factory() as session:
            result = await session.execute(query)
    """
    global _primary_session_factory
    if _primary_session_factory is None:
        engine = create_primary_engine()
        _primary_session_factory = async_sessionmaker(
            engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _primary_session_factory


async def get_primary_session() -> AsyncSession:
    """Gera uma sessão async do banco principal.

    Uso como dependency injection no FastAPI:
        async def endpoint(session = Depends(get_primary_session)):
            ...
    """
    factory = get_primary_session_factory()
    async with factory() as session:
        yield session  # type: ignore[misc]


async def close_primary_engine() -> None:
    """Fecha o engine e libera conexões do pool.

    Deve ser chamado no shutdown da aplicação (lifespan).
    """
    global _primary_engine, _primary_session_factory
    if _primary_engine is not None:
        await _primary_engine.dispose()
        _primary_engine = None
        _primary_session_factory = None
