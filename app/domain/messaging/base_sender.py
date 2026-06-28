"""
BaseSender — Interface para envio de mensagens (Outbound).

Camada: domain
Propósito: Definir contrato para disparos de mensagens aos canais (ex: WhatsApp, Kommo).
"""
from abc import ABC, abstractmethod


class BaseSender(ABC):
    """Interface abstrata para envio de mensagens aos clientes."""

    @abstractmethod
    async def send_message(self, recipient_id: str, content: str, **kwargs) -> bool:
        """Envia uma mensagem de volta ao cliente.

        Args:
            recipient_id: O identificador do destinatário (telefone, ID do lead, etc.)
            content: O texto da mensagem a ser enviada.
            kwargs: Parâmetros extras necessários para a implementação específica.

        Returns:
            bool: True se a mensagem foi enviada com sucesso, False caso contrário.
        """
        pass
