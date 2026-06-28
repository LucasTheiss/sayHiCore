"""
KommoAdapter — Adapter para Kommo CRM.

Camada: entrypoint
Propósito: Normalizar payloads do Kommo CRM para NormalizedMessage.
           Implementa a interface WebhookAdapter definida em base.py.
Dependências externas: (nenhuma além de stdlib e pydantic)
Regra arquitetural: Sabe interpretar APENAS o payload do Kommo.
                    Não contém lógica de negócio.

IMPORTANTE: O Kommo envia dados em formato application/x-www-form-urlencoded,
            não JSON. O FastAPI parseia isso como form data. O adapter
            recebe o body já convertido em dict.

Payload de referência (docs/.examplehooks.txt):
    {
        "account[subdomain]": "movemedical",
        "account[id]": "36204735",
        "message[add][0][id]": "4f75309e-...",
        "message[add][0][chat_id]": "d3480531-...",
        "message[add][0][text]": "me passe opção...",
        "message[add][0][created_at]": "1782219774",
        "message[add][0][message_type]": "text",
        "message[add][0][type]": "incoming",
        "message[add][0][author][id]": "543c7f93-...",
        "message[add][0][author][name]": "Laís"
    }
"""
import uuid
from datetime import datetime, timezone

from app.entrypoint.webhooks.adapters.base import WebhookAdapter
from app.entrypoint.webhooks.schemas import (
    ChannelEnum,
    ContentTypeEnum,
    NormalizedMessage,
)

# Mapeamento de message_type do Kommo para ContentTypeEnum
_KOMMO_TYPE_MAP: dict[str, ContentTypeEnum] = {
    "text": ContentTypeEnum.TEXT,
    "file": ContentTypeEnum.DOCUMENT,
    "picture": ContentTypeEnum.IMAGE,
    "voice": ContentTypeEnum.AUDIO,
}


class KommoAdapter(WebhookAdapter):
    """Adapter para Kommo CRM.

    Normaliza payloads do Kommo para NormalizedMessage.
    O Kommo envia form-encoded data com chaves no formato bracket notation:
    account[id], message[add][0][text], etc.

    source_key: campo 'account[id]' do payload (ex: '36204735').
    """

    def extract_source_key(self, raw_payload: dict) -> str:
        """Extrai account_id do payload do Kommo.

        O campo 'account[id]' identifica a conta Kommo que enviou
        o webhook. Usado para resolver o tenant_id.

        Raises:
            ValueError: se 'account[id]' não está presente.
        """
        account_id = raw_payload.get("account[id]")
        if not account_id:
            raise ValueError(
                "Payload do Kommo não contém campo 'account[id]'. "
                f"Campos disponíveis: {list(raw_payload.keys())}"
            )
        return str(account_id)

    def is_relevant_event(self, raw_payload: dict) -> bool:
        """Filtra apenas mensagens de entrada (incoming).

        O Kommo envia webhooks para:
        - message[add]: nova mensagem (relevante se incoming)
        - message[update]: atualização (ignorar)
        - note[add]: nota interna (ignorar)
        - etc.

        Filtra: apenas message[add] com type=incoming.
        """
        # Verificar se é um evento de mensagem
        message_id = raw_payload.get("message[add][0][id]")
        if not message_id:
            return False

        # Filtrar apenas mensagens incoming (do lead, não do operador)
        msg_type = raw_payload.get("message[add][0][type]", "")
        return msg_type == "incoming"

    def normalize(
        self,
        raw_payload: dict,
        tenant_id: uuid.UUID,
        correlation_id: uuid.UUID,
    ) -> NormalizedMessage:
        """Converte payload do Kommo em NormalizedMessage.

        Extrai:
        - message_id: message[add][0][id]
        - sender_id: message[add][0][author][id]
        - sender_name: message[add][0][author][name]
        - content: message[add][0][text]
        - content_type: mapeado de message[add][0][message_type]
        - timestamp: message[add][0][created_at] (epoch -> UTC datetime)
        """
        # message_id
        message_id = raw_payload.get("message[add][0][id]", "")
        if not message_id:
            raise ValueError("Payload Kommo sem message ID")

        # sender_id — author id ou contact_id
        sender_id = (
            raw_payload.get("message[add][0][author][id]", "")
            or raw_payload.get("message[add][0][contact_id]", "")
        )
        if not sender_id:
            raise ValueError("Payload Kommo sem sender ID")

        # sender_name
        sender_name = raw_payload.get("message[add][0][author][name]")

        # content
        content = raw_payload.get("message[add][0][text]", "")

        # content_type
        kommo_type = raw_payload.get("message[add][0][message_type]", "text")
        content_type = _KOMMO_TYPE_MAP.get(kommo_type, ContentTypeEnum.TEXT)

        # timestamp
        created_at = raw_payload.get("message[add][0][created_at]", "0")
        timestamp = datetime.fromtimestamp(
            int(created_at),
            tz=timezone.utc,
        )

        return NormalizedMessage(
            message_id=str(message_id),
            tenant_id=tenant_id,
            channel=ChannelEnum.KOMMO,
            sender_id=str(sender_id),
            sender_name=sender_name,
            content_type=content_type,
            content=content,
            timestamp=timestamp,
            raw_payload=raw_payload,
            correlation_id=correlation_id,
        )
