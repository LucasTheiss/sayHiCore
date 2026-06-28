"""
Conversation Schemas — Modelos internos de conversa e sessão.

Camada: domain
Propósito: Representar o estado da conversa em memória durante
           o processamento. Schemas internos usados pelo pipeline
           e pelo SessionManager.
Dependências externas: pydantic (permitido no domain)
Regra arquitetural: Sem imports de FastAPI, Celery, SQLAlchemy ou Redis.

Exemplo de uso:
    context = SessionContext(
        session_id="hash...",
        tenant_id=uuid,
        messages=[Message(role="user", content="Olá")],
    )
"""
import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class Message(BaseModel):
    """Mensagem individual na conversa.

    Diferente de AIMessage (domain/ai/schemas.py), este schema
    é para o contexto conversacional geral, não apenas para
    envio ao LLM.
    """

    role: str = Field(
        ...,
        description="Papel: user, assistant, system",
    )
    content: str = Field(
        ...,
        description="Conteúdo da mensagem",
    )
    timestamp: datetime | None = Field(
        default=None,
        description="Timestamp da mensagem",
    )
    message_type: str = Field(
        default="text",
        description="Tipo: text, audio, image, document, button_reply",
    )


class SessionContext(BaseModel):
    """Contexto da sessão conversacional ativa.

    Mantido no Redis durante a sessão ativa.
    Contém o histórico recente de mensagens e metadata.

    session_id = hash(tenant_id + sender_id + channel)
    """

    session_id: str = Field(
        ...,
        description="Hash derivado de tenant_id + sender_id + channel",
    )
    tenant_id: uuid.UUID = Field(
        ...,
        description="UUID do tenant",
    )
    sender_id: str = Field(
        ...,
        description="Identificador do remetente",
    )
    channel: str = Field(
        default="whatsapp",
        description="Canal de origem",
    )
    messages: list[Message] = Field(
        default_factory=list,
        description="Histórico de mensagens da sessão ativa",
    )
    chat_id: int | None = Field(
        default=None,
        description="ID do chat no banco (se já existe)",
    )
    is_new_session: bool = Field(
        default=True,
        description="Se é uma sessão nova (primeiro contato ou sessão expirada)",
    )
    summary: str | None = Field(
        default=None,
        description="Resumo da sessão anterior (se save_summary_on_expiry=true)",
    )
    created_at: datetime | None = Field(
        default=None,
        description="Timestamp de criação da sessão",
    )

    def add_message(self, role: str, content: str, **kwargs) -> None:  # type: ignore[no-untyped-def]
        """Adiciona uma mensagem ao histórico da sessão."""
        self.messages.append(
            Message(role=role, content=content, **kwargs)
        )

    def get_recent_messages(self, max_turns: int = 20) -> list[Message]:
        """Retorna as últimas N mensagens do histórico.

        Args:
            max_turns: Máximo de mensagens a retornar.
                       Configurável por tenant (session.max_history_turns).
        """
        return self.messages[-max_turns:]

    def to_cache_dict(self) -> dict:
        """Serializa para armazenamento no Redis cache."""
        return self.model_dump(mode="json")

    @classmethod
    def from_cache_dict(cls, data: dict) -> "SessionContext":
        """Reconstrói a partir de dados do Redis cache."""
        return cls.model_validate(data)
