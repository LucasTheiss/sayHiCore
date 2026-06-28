"""
KommoSender — Implementação do sender para a Kommo API.

Camada: infrastructure
Propósito: Enviar mensagens utilizando a API REST do Kommo.
"""
import httpx
import structlog
from typing import Any

from app.domain.messaging.base_sender import BaseSender

logger = structlog.get_logger(__name__)


class KommoSender(BaseSender):
    """Sender para Kommo API.
    
    Por padrão, estamos adicionando uma Nota no Lead correspondente ao recipient_id.
    """

    def __init__(self, credentials: dict[str, str]):
        """Inicializa o sender.

        Args:
            credentials: Dicionário contendo 'base_url' (ex: https://dominio.kommo.com)
                         e 'access_token'.
        """
        self.base_url = credentials.get("base_url", "https://kommo.com").rstrip("/")
        self.access_token = credentials.get("access_token", "")

    async def send_message(self, recipient_id: str, content: str, **kwargs: Any) -> bool:
        """Envia resposta de volta ao Kommo.

        Args:
            recipient_id: O ID do Lead no Kommo.
            content: O conteúdo de texto a ser inserido como nota.
        """
        url = f"{self.base_url}/api/v4/leads/{recipient_id}/notes"
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json"
        }
        
        # O ID entity_type 2 representa Lead, payload é lista de notas
        payload = [
            {
                "note_type": "common",
                "params": {
                    "text": content
                }
            }
        ]

        log = logger.bind(recipient_id=recipient_id, channel="kommo")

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
