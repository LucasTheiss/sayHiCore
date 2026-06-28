"""
EvolutionAdapter — Adapter para Evolution API (WhatsApp).

Camada: entrypoint
Propósito: Normalizar payloads da Evolution API para NormalizedMessage.
           Implementa a interface WebhookAdapter definida em base.py.
Dependências externas: (nenhuma além de stdlib e pydantic)
Regra arquitetural: Sabe interpretar APENAS o payload da Evolution API.
                    Não contém lógica de negócio.

Payload de referência (docs/.examplehooks.txt):
    {
        "event": "messages.upsert",
        "instance": "iatemarinesdr",
        "data": {
            "key": {"remoteJid": "554198875687@s.whatsapp.net", "id": "..."},
            "pushName": "Dimingos",
            "message": {"conversation": "Não. Ainda não."},
            "messageType": "conversation",
            "messageTimestamp": 1782265409
        }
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


# Mapeamento de messageType da Evolution para ContentTypeEnum
_EVOLUTION_TYPE_MAP: dict[str, ContentTypeEnum] = {
    "conversation": ContentTypeEnum.TEXT,
    "extendedTextMessage": ContentTypeEnum.TEXT,
    "audioMessage": ContentTypeEnum.AUDIO,
    "imageMessage": ContentTypeEnum.IMAGE,
    "documentMessage": ContentTypeEnum.DOCUMENT,
    "documentWithCaptionMessage": ContentTypeEnum.DOCUMENT,
    "buttonsResponseMessage": ContentTypeEnum.BUTTON_REPLY,
    "listResponseMessage": ContentTypeEnum.BUTTON_REPLY,
    "templateButtonReplyMessage": ContentTypeEnum.BUTTON_REPLY,
}

# Eventos da Evolution que são mensagens de entrada relevantes
_RELEVANT_EVENTS = {"messages.upsert"}


class EvolutionAdapter(WebhookAdapter):
    """Adapter para Evolution API (WhatsApp).

    Normaliza payloads da Evolution API para NormalizedMessage.
    Suporta tipos: text, audio, image, document, button_reply.

    source_key: campo 'instance' do payload (ex: 'iatemarinesdr').
    """

    def extract_source_key(self, raw_payload: dict) -> str:
        """Extrai instanceName do payload da Evolution.

        O campo 'instance' identifica qual instância WhatsApp
        enviou a mensagem. Usado para resolver o tenant_id.

        Raises:
            ValueError: se 'instance' não está presente no payload.
        """
        instance = raw_payload.get("instance")
        if not instance:
            raise ValueError(
                "Payload da Evolution API não contém campo 'instance'. "
                f"Campos disponíveis: {list(raw_payload.keys())}"
            )
        return str(instance)

    def is_relevant_event(self, raw_payload: dict) -> bool:
        """Filtra apenas eventos de mensagem de entrada.

        A Evolution envia vários tipos de evento:
        - messages.upsert: mensagem nova (relevante)
        - messages.update: update de status (ignorar)
        - connection.update: mudança de conexão (ignorar)
        - etc.

        Além disso, filtra mensagens enviadas pelo próprio bot (fromMe=True).
        """
        event = raw_payload.get("event", "")
        if event not in _RELEVANT_EVENTS:
            return False

        # Ignorar mensagens enviadas pelo próprio bot
        data = raw_payload.get("data", {})
        key = data.get("key", {})
        if key.get("fromMe", False):
            return False

        return True

    def normalize(
        self,
        raw_payload: dict,
        tenant_id: uuid.UUID,
        correlation_id: uuid.UUID,
    ) -> NormalizedMessage:
        """Converte payload da Evolution API em NormalizedMessage.

        Extrai:
        - message_id: data.key.id
        - sender_id: data.key.remoteJid (limpo do @s.whatsapp.net)
        - sender_name: data.pushName
        - content: texto da mensagem
        - content_type: mapeado de data.messageType
        - timestamp: data.messageTimestamp (epoch -> UTC datetime)
        """
        data = raw_payload.get("data", {})
        key = data.get("key", {})
        message = data.get("message", {})

        # message_id
        message_id = key.get("id", "")
        if not message_id:
            raise ValueError("Payload Evolution sem message ID (data.key.id)")

        # sender_id — remover sufixo @s.whatsapp.net
        remote_jid = key.get("remoteJid", "")
        sender_id = remote_jid.split("@")[0] if remote_jid else ""
        if not sender_id:
            raise ValueError(
                "Payload Evolution sem sender (data.key.remoteJid)"
            )

        # sender_name
        sender_name = data.get("pushName")

        # content_type
        message_type = data.get("messageType", "conversation")
        content_type = _EVOLUTION_TYPE_MAP.get(
            message_type,
            ContentTypeEnum.TEXT,
        )

        # content — extrair texto de diferentes tipos de mensagem
        content = self._extract_content(message, message_type)

        # timestamp — epoch seconds -> UTC datetime
        timestamp_epoch = data.get("messageTimestamp", 0)
        timestamp = datetime.fromtimestamp(
            int(timestamp_epoch),
            tz=timezone.utc,
        )

        return NormalizedMessage(
            message_id=message_id,
            tenant_id=tenant_id,
            channel=ChannelEnum.WHATSAPP,
            sender_id=sender_id,
            sender_name=sender_name,
            content_type=content_type,
            content=content,
            timestamp=timestamp,
            raw_payload=raw_payload,
            correlation_id=correlation_id,
        )

    def _extract_content(self, message: dict, message_type: str) -> str:
        """Extrai o conteúdo textual de acordo com o tipo de mensagem.

        Args:
            message: Dict 'message' do payload Evolution.
            message_type: Tipo da mensagem (conversation, audioMessage, etc.)

        Returns:
            Texto da mensagem ou URL do arquivo.
        """
        # Texto simples
        if message_type in ("conversation", "extendedTextMessage"):
            return (
                message.get("conversation", "")
                or message.get("extendedTextMessage", {}).get("text", "")
            )

        # Áudio
        if message_type == "audioMessage":
            audio = message.get("audioMessage", {})
            return audio.get("url", "[audio]")

        # Imagem
        if message_type == "imageMessage":
            image = message.get("imageMessage", {})
            caption = image.get("caption", "")
            url = image.get("url", "[image]")
            return caption if caption else url

        # Documento
        if message_type in ("documentMessage", "documentWithCaptionMessage"):
            doc = message.get("documentMessage", {})
            if not doc:
                doc = message.get("documentWithCaptionMessage", {}).get(
                    "message", {}
                ).get("documentMessage", {})
            return doc.get("fileName", doc.get("url", "[document]"))

        # Button reply
        if message_type in (
            "buttonsResponseMessage",
            "listResponseMessage",
            "templateButtonReplyMessage",
        ):
            btn = message.get(message_type, {})
            return (
                btn.get("selectedButtonId", "")
                or btn.get("selectedDisplayText", "")
                or btn.get("singleSelectReply", {}).get("selectedRowId", "")
                or "[button_reply]"
            )

        # Fallback
        return str(message) if message else "[unknown]"
