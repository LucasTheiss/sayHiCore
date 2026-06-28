"""
ORM Models — chats, chat_messages, dados_cliente, documents, biblioteca_respostas.

Camada: infrastructure
Propósito: Definir as tabelas de conversação e dados de clientes no PostgreSQL principal.
           Inclui tabelas de embeddings (pgvector) para RAG.
Dependências externas: sqlalchemy, pgvector
Regra arquitetural: Único local onde a estrutura dessas tabelas é definida em código.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Index,
    Integer,
    Numeric,
    Text,
    ForeignKey,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.infrastructure.models import Base

# pgvector — importação condicional para compatibilidade em ambientes sem a extensão
try:
    from pgvector.sqlalchemy import Vector
except ImportError:
    Vector = None  # type: ignore[assignment, misc]


class Chat(Base):
    """Tabela chats — sessão de conversa.

    Representa uma sessão de conversa entre o sistema e um lead.
    Adaptada para multi-tenant com tenant_id e correlation_id.

    session_id = hash(tenant_id + phone + channel) — usado para
    recuperar sessão ativa no Redis.
    """

    __tablename__ = "chats"

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    phone: Mapped[str] = mapped_column(Text, nullable=False)
    channel: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="whatsapp",
        server_default="'whatsapp'",
    )
    session_id: Mapped[str] = mapped_column(Text, nullable=False)
    correlation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
    )
    etapa_followup: Mapped[float | None] = mapped_column(
        Numeric,
        nullable=True,
    )
    atendimento_manual: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
        default=False,
        server_default="false",
    )
    cliente_respondeu: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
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
    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="chat",
        lazy="selectin",
    )

    __table_args__ = (
        Index("idx_chats_tenant_phone", "tenant_id", "phone"),
        Index("idx_chats_session", "session_id"),
    )

    def __repr__(self) -> str:
        return f"<Chat(id={self.id}, tenant_id={self.tenant_id}, phone='{self.phone}')>"


class ChatMessage(Base):
    """Tabela chat_messages — histórico completo de mensagens.

    Enriquecida com campos de observabilidade: tokens_used, cost_usd,
    latency_ms para medição de custos por tenant e billing por uso.

    tenant_id é desnormalizado de chats para facilitar queries de
    analytics sem join.
    """

    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
    )
    chat_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("chats.id"),
        nullable=False,
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    correlation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
    )
    lead_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    phone: Mapped[str] = mapped_column(Text, nullable=False)
    user_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    bot_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    message_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    active: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
        default=True,
        server_default="true",
    )
    ai_provider: Mapped[str | None] = mapped_column(Text, nullable=True)
    tokens_used: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_usd: Mapped[float | None] = mapped_column(
        Numeric(10, 6),
        nullable=True,
    )
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default="now()",
    )

    # Relationships
    chat: Mapped["Chat"] = relationship(back_populates="messages")

    __table_args__ = (
        Index("idx_chat_messages_chat", "chat_id"),
        Index("idx_chat_messages_tenant", "tenant_id"),
        Index("idx_chat_messages_correlation", "correlation_id"),
    )

    def __repr__(self) -> str:
        return f"<ChatMessage(id={self.id}, chat_id={self.chat_id}, type='{self.message_type}')>"


class DadosCliente(Base):
    """Tabela dados_cliente — perfil do lead.

    Campos universais permanecem como colunas. Campos específicos de
    negócio por tenant são armazenados em dados_negocio JSONB.

    Exemplo dados_negocio para tenant de barcos:
    {"estagio": "qualificado", "funil": "vendas", "possui_barco": "sim"}

    Regra: NUNCA adicionar colunas fixas para dados de negócio — usar
    dados_negocio JSONB. Isso quebraria o modelo multi-tenant.
    """

    __tablename__ = "dados_cliente"

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    telefone: Mapped[str] = mapped_column(Text, nullable=False)
    nomewpp: Mapped[str | None] = mapped_column(Text, nullable=True)
    como_chamar: Mapped[str | None] = mapped_column(Text, nullable=True)
    lead_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    contact_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    atendimento_ia: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )
    atendimento: Mapped[str | None] = mapped_column(Text, nullable=True)
    venda_perdida: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
        default=False,
        server_default="false",
    )
    motivo_perda: Mapped[str | None] = mapped_column(Text, nullable=True)
    tem_duplicata_kommo: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
        default=False,
        server_default="false",
    )
    dados_negocio: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
        default=dict,
        server_default="'{}'",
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

    __table_args__ = (
        Index("idx_dados_cliente_tenant_phone", "tenant_id", "telefone"),
        Index(
            "idx_dados_cliente_negocio",
            "dados_negocio",
            postgresql_using="gin",
        ),
    )

    def __repr__(self) -> str:
        return (
            f"<DadosCliente(id={self.id}, tenant_id={self.tenant_id}, "
            f"telefone='{self.telefone}')>"
        )


class Document(Base):
    """Tabela documents — documentos base para RAG.

    Usa pgvector para busca semântica por similaridade.
    Requer a extensão pgvector no PostgreSQL.
    """

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_: Mapped[dict | None] = mapped_column(
        "metadata",
        JSONB,
        nullable=True,
    )
    embedding = mapped_column(
        Vector(1536) if Vector is not None else Text,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default="now()",
    )

    __table_args__ = (
        Index("idx_documents_tenant", "tenant_id"),
    )

    def __repr__(self) -> str:
        return f"<Document(id={self.id}, tenant_id={self.tenant_id})>"


class BibliotecaResposta(Base):
    """Tabela biblioteca_respostas — respostas pré-aprovadas para busca semântica.

    Usa pgvector para busca por similaridade.
    is_active permite desativar respostas sem remover da biblioteca.
    """

    __tablename__ = "biblioteca_respostas"

    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id"),
        nullable=False,
    )
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_: Mapped[dict | None] = mapped_column(
        "metadata",
        JSONB,
        nullable=True,
    )
    embedding = mapped_column(
        Vector(1536) if Vector is not None else Text,
        nullable=True,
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

    __table_args__ = (
        Index("idx_biblioteca_tenant", "tenant_id"),
    )

    def __repr__(self) -> str:
        return f"<BibliotecaResposta(id={self.id}, tenant_id={self.tenant_id})>"
