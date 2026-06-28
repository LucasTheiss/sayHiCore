"""
MessagingFactory — Fábrica de instâncias de Sender (Outbound Messaging).

Camada: infrastructure
Propósito: Resolver e instanciar o sender correto com base no canal solicitado.
"""
from app.domain.messaging.base_sender import BaseSender
from app.domain.tenant.schemas import ChannelsConfig
from app.infrastructure.messaging.evolution import EvolutionSender
from app.infrastructure.messaging.kommo import KommoSender


class MessagingFactory:
    """Fábrica para instanciar senders de mensagens dinamicamente."""

    @staticmethod
    def get_sender(channel_name: str, config: ChannelsConfig) -> BaseSender:
        """Retorna a instância correta de BaseSender baseada no nome do canal.

        Args:
            channel_name: Nome do canal (ex: "whatsapp", "kommo").
            config: A configuração de canais do tenant contendo as credenciais.

        Raises:
            ValueError: Se o canal não for suportado ou não houver sender correspondente.

        Returns:
            BaseSender: Instância do sender.
        """
        if channel_name == "kommo":
            return KommoSender(config.kommo.credentials)
        elif channel_name == "whatsapp":
            return EvolutionSender(config.whatsapp.credentials)
        
        raise ValueError(f"Canal de mensageria não suportado: {channel_name}")
