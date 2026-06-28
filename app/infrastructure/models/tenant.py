"""
ORM Models — tenants e webhook_sources.

Camada: infrastructure
Propósito: Definir as tabelas tenants e webhook_sources no PostgreSQL principal.
           Estas tabelas são o núcleo do modelo multi-tenant.
Dependências externas: sqlalchemy
Regra arquitetural: Único local onde a estrutura dessas tabelas é definida em código.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    ForeignKey,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.models import Base


class Tenant(Base):
    """Tabela tenants — núcleo do modelo multi-tenant.

    Cada cliente da plataforma é um registro nesta tabela.
    O campo config (JSONB) contém toda a configuração do pipeline,
    módulos ativos, parâmetros de IA e sessão.

    Regra: schema_version é obrigatório e deve ser incrementado a cada
    mudança estrutural do JSONB.
    """

    __tablename__ = "tenants"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    config: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default="'{}'",
    )
    schema_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default="now()",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default="now()",
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # Relationships
    webhook_sources: Mapped[list["WebhookSource"]] = relationship(
        back_populates="tenant",
        lazy="selectin",
    )

    __table_args__ = (
        Index("idx_tenants_config", "config", postgresql_using="gin"),
    )

    def __repr__(self) -> str:
        return f"<Tenant(id={self.id}, name='{self.name}', active={self.is_active})>"


class WebhookSource(Base):
    """Tabela webhook_sources — resolução de instância para tenant.

    Mapeia identificadores de instância dos provedores (source_key)
    para tenant_id. Permite que múltiplos clientes usem o mesmo
    servidor Evolution API em instâncias separadas.

    Adicionar um novo cliente = inserir um registro nesta tabela.
    Sem deploy. Sem alteração de código.

    Regra: source_key é UNIQUE — cada instância pertence a exatamente um tenant.
    """

    __tablename__ = "webhook_sources"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    source_key: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        unique=True,
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default="now()",
    )

    # Relationships
    tenant: Mapped["Tenant"] = relationship(back_populates="webhook_sources")

    __table_args__ = (
        Index("idx_webhook_sources_tenant", "tenant_id"),
    )

    def __repr__(self) -> str:
        return (
            f"<WebhookSource(source_key='{self.source_key}', "
            f"provider='{self.provider}', tenant_id={self.tenant_id})>"
        )
