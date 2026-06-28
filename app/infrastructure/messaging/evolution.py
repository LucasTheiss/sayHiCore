"""
EvolutionSender — Implementação do sender para a Evolution API (WhatsApp).

Camada: infrastructure
Propósito: Enviar mensagens utilizando a API HTTP da Evolution.
"""
import httpx
import structlog
from typing import Any

from app.domain.messaging.base_sender import BaseSender

logger = structlog.get_logger(__name__)


class EvolutionSender(BaseSender):
    """Sender para Evolution API."""

    def __init__(self, credentials: dict[str, str]):
        """Inicializa o sender.

        Args:
            credentials: Dicionário contendo 'base_url', 'api_key' e 'instance_name'.
        """
        self.base_url = credentials.get("base_url", "http://localhost:8080").rstrip("/")
        self.api_key = credentials.get("api_key", "")
        self.instance_name = credentials.get("instance_name", "sayhi")

    async def send_message(self, recipient_id: str, content: str, **kwargs: Any) -> bool:
        """Envia mensagem de texto via Evolution API.

        Args:
            recipient_id: O número de telefone do destinatário (ex: 5511999999999).
            content: O conteúdo de texto.
        """
        url = f"{self.base_url}/message/sendText/{self.instance_name}"
        headers = {
            "Content-Type": "application/json",
            "apikey": self.api_key
        }
        payload = {
            "number": recipient_id,
            "text": content
        }

        log = logger.bind(recipient_id=recipient_id, channel="evolution")

        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(url, json=payload, headers=headers, timeout=10.0)
                response.raise_for_status()
                log.info("message_sent_success")
                return True
        except httpx.HTTPError as e:
            log.error("message_send_failed", error=str(e))
            return False
        except Exception as e:
            log.error("message_send_unexpected_error", error=str(e), error_type=type(e).__name__)
            return False
