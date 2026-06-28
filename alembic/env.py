"""
Alembic env.py — Configuração async para migrations.

Camada: configuração de infraestrutura (alembic)
Dependências externas: alembic, sqlalchemy, asyncpg
Propósito: Executar migrations de banco de dados de forma assíncrona
          usando o mesmo engine do projeto.
"""
import asyncio
import os
from logging.config import fileConfig

from alembic import context
from dotenv import load_dotenv
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

# Carregar variáveis de ambiente
load_dotenv()

# Importar Base e todos os modelos para auto-discovery
from app.infrastructure.models import Base  # noqa: E402

# Configuração do Alembic
config = context.config

# Configurar logging
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# MetaData dos modelos para autogenerate
target_metadata = Base.metadata

# Sobrescrever connection string com variável de ambiente
database_url = os.getenv("DATABASE_URL_PRIMARY", "")
if database_url:
    config.set_main_option("sqlalchemy.url", database_url)


def run_migrations_offline() -> None:
    """Executa migrations no modo 'offline'.

    Gera SQL sem conectar ao banco.
    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection):  # type: ignore[no-untyped-def]
    """Callback de execução de migrations."""
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Executa migrations no modo 'online' com engine async."""
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Executa migrations no modo 'online'."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
