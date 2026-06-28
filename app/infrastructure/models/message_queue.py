"""
ORM Model — message_queue (banco operacional).

Camada: infrastructure
Propósito: Registrar cada webhook recebido antes do processamento.
           Permite rastreabilidade completa e reprocessamento em caso de falha.
Dependências externas: sqlalchemy
Regra arquitetural: Esta tabela fica no banco OPERACIONAL (Railway),
                    não no principal. Não possui FK para tenants pois
                    os bancos são instâncias separadas.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    DateTime,
    Index,
    Integer,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, DeclarativeBase


class OperationalBase(DeclarativeBase):
    """Base separada para modelos do banco operacional.

    Necessária pois o banco operacional é uma instância PostgreSQL
    distinta do banco principal. O Alembic pode gerar migrations
    separadas para cada base quando necessário.
    """
    pass


class MessageQueue(OperationalBase):
    """Tabela message_queue — fila persistente de mensagens recebidas.

    Cada webhook recebido gera um registro com status 'pending'.
    O worker atualiza o status conforme processa.

    Regra: tenant_id NÃO é FK — este banco não possui a tabela tenants.
    Regra: message_id é usado para deduplicação (provedores reenviam webhooks).

    Status possíveis:
    - pending: recebido, aguardando processamento
    - processing: sendo processado pelo worker
    - completed: processado com sucesso
    - failed: falha no processamento (ver error_message)
    - deduplicated: descartado por duplicação
    """

    __tablename__ = "message_queue"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    correlation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    message_id: Mapped[str] = mapped_column(Text, nullable=False)
    raw_payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    normalized_payload: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="pending",
        server_default="'pending'",
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default="now()",
    )
    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    __table_args__ = (
        Index("idx_message_queue_status", "status"),
        Index("idx_message_queue_tenant", "tenant_id"),
        Index("idx_message_queue_message_id", "message_id"),
        Index("idx_message_queue_correlation", "correlation_id"),
    )

    def __repr__(self) -> str:
        return (
            f"<MessageQueue(id={self.id}, provider='{self.provider}', "
            f"status='{self.status}')>"
        )
