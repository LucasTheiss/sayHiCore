"""
Infrastructure Models — Base SQLAlchemy e exportação de todos os modelos.

Camada: infrastructure
Propósito: Ponto central de importação de todos os modelos ORM.
           O Alembic importa Base daqui para auto-discovery de tabelas.
Dependências externas: sqlalchemy
"""
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base class para todos os modelos SQLAlchemy do projeto."""
    pass


# Importar todos os modelos para garantir que o Alembic os detecte
from app.infrastructure.models.tenant import Tenant, WebhookSource  # noqa: E402, F401
from app.infrastructure.models.conversation import (  # noqa: E402, F401
    Chat,
    ChatMessage,
    DadosCliente,
    Document,
    BibliotecaResposta,
)
from app.infrastructure.models.message_queue import MessageQueue  # noqa: E402, F401

__all__ = [
    "Base",
    "Tenant",
    "WebhookSource",
    "Chat",
    "ChatMessage",
    "DadosCliente",
    "Document",
    "BibliotecaResposta",
    "MessageQueue",
]
