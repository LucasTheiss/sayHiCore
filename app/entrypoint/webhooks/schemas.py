"""
Webhook Schemas — NormalizedMessage e enums de canal/conteúdo.

Camada: entrypoint
Propósito: Definir o schema NormalizedMessage que é o contrato interno
           padronizado após a normalização de qualquer webhook externo.
           Todos os Adapters produzem NormalizedMessage.
Dependências externas: pydantic
Regra arquitetural: Este é um schema de contrato externo (entrada).
                    Fica em entrypoint/, não em domain/.

Exemplo de uso:
    msg = NormalizedMessage(
        message_id="ABC123",
        tenant_id=uuid4(),
        channel=ChannelEnum.WHATSAPP,
        sender_id="5541999999999",
        content_type=ContentTypeEnum.TEXT,
        content="Olá!",
        timestamp=datetime.utcnow(),
        raw_payload={"event": "messages.upsert", ...},
        correlation_id=uuid4(),
    )
"""
import uuid
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field


class ChannelEnum(str, Enum):
    """Canais de comunicação suportados."""

    WHATSAPP = "whatsapp"
    KOMMO = "kommo"
    TELEGRAM = "telegram"


class ContentTypeEnum(str, Enum):
    """Tipos de conteúdo suportados."""

    TEXT = "text"
    AUDIO = "audio"
    IMAGE = "image"
    DOCUMENT = "document"
    BUTTON_REPLY = "button_reply"


class NormalizedMessage(BaseModel):
    """Mensagem normalizada — contrato interno da plataforma.

    Todo webhook recebido, independente do provedor, é convertido
    para este formato antes de ser enfileirado.

    Campos:
        message_id: ID único do provedor, usado para deduplicação.
        tenant_id: Resolvido via webhook_sources.
        channel: Canal de origem da mensagem.
        sender_id: Identificador do remetente no canal.
        content_type: Tipo de conteúdo da mensagem.
        content: Texto ou URL do conteúdo.
        timestamp: Timestamp UTC normalizado.
        raw_payload: Payload completo original para auditoria.
        correlation_id: UUID v4 gerado no gateway para rastreabilidade.
    """

    message_id: str = Field(
        ...,
        description="ID único da mensagem no provedor. Usado para deduplicação.",
    )
    tenant_id: uuid.UUID = Field(
        ...,
        description="ID do tenant resolvido via webhook_sources.",
    )
    channel: ChannelEnum = Field(
        ...,
        description="Canal de origem: WHATSAPP, KOMMO, TELEGRAM.",
    )
    sender_id: str = Field(
        ...,
        description="Identificador do remetente no canal (telefone, contact_id, etc.).",
    )
    sender_name: str | None = Field(
        default=None,
        description="Nome do remetente (pushName do WhatsApp, author name do Kommo).",
    )
    content_type: ContentTypeEnum = Field(
        ...,
        description="Tipo de conteúdo: TEXT, AUDIO, IMAGE, DOCUMENT, BUTTON_REPLY.",
    )
    content: str = Field(
        ...,
        description="Texto da mensagem ou URL do arquivo.",
    )
    timestamp: datetime = Field(
        ...,
        description="Timestamp UTC normalizado da mensagem.",
    )
    raw_payload: dict = Field(
        ...,
        description="Payload completo original do webhook para auditoria.",
    )
    correlation_id: uuid.UUID = Field(
        ...,
        description="UUID v4 gerado no gateway. Propagado por toda a cadeia.",
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "message_id": "AC58ED576C82AC8B1F42829FFADBA700",
                    "tenant_id": "550e8400-e29b-41d4-a716-446655440000",
                    "channel": "whatsapp",
                    "sender_id": "554198875687",
                    "sender_name": "Dimingos",
                    "content_type": "text",
                    "content": "Não. Ainda não.",
                    "timestamp": "2026-06-23T22:43:29Z",
                    "raw_payload": {},
                    "correlation_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
                }
            ]
        }
    }
