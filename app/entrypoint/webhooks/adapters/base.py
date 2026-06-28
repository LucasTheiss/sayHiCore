"""
WebhookAdapter — Interface abstrata para normalização de webhooks.

Camada: entrypoint
Propósito: Definir a interface que todos os Adapters de webhook devem
           implementar. Adapter Pattern: cada provedor possui implementação
           isolada e testável.
Dependências externas: abc (stdlib)
Regra arquitetural: Interface definida aqui, implementações concretas
                    ficam em evolution.py, kommo.py, etc.

Exemplo de implementação:
    class EvolutionAdapter(WebhookAdapter):
        def extract_source_key(self, raw_payload: dict) -> str:
            return raw_payload["instance"]

        def normalize(self, raw_payload, tenant_id, correlation_id) -> NormalizedMessage:
            ...
"""
import uuid
from abc import ABC, abstractmethod

from app.entrypoint.webhooks.schemas import NormalizedMessage


class WebhookAdapter(ABC):
    """Interface abstrata para normalização de webhooks de provedores externos.

    Cada provedor de webhook (Evolution API, Kommo, etc.) tem seu
    próprio Adapter que implementa esta interface.

    Métodos:
        extract_source_key: extrai o identificador da instância do payload.
        normalize: converte payload bruto em NormalizedMessage.

    Regras:
        - extract_source_key é chamado ANTES da resolução de tenant.
        - normalize é chamado DEPOIS da resolução de tenant (tenant_id já conhecido).
        - O correlation_id é gerado pelo gateway e passado ao normalize.
    """

    @abstractmethod
    def extract_source_key(self, raw_payload: dict) -> str:
        """Extrai o identificador da instância/conta do payload bruto.

        Este source_key é usado para resolver o tenant_id via
        tabela webhook_sources (com cache Redis TTL 5 min).

        Args:
            raw_payload: Payload bruto do webhook.

        Returns:
            source_key: string identificando a instância
            (ex: instanceName da Evolution, account_id do Kommo).

        Raises:
            ValueError: se o payload não contém o campo esperado.
        """
        ...

    @abstractmethod
    def normalize(
        self,
        raw_payload: dict,
        tenant_id: uuid.UUID,
        correlation_id: uuid.UUID,
    ) -> NormalizedMessage:
        """Converte payload bruto do provedor em NormalizedMessage.

        Args:
            raw_payload: Payload bruto recebido do webhook.
            tenant_id: UUID do tenant resolvido via webhook_sources.
            correlation_id: UUID v4 gerado no gateway para rastreabilidade.

        Returns:
            NormalizedMessage com todos os campos preenchidos.

        Raises:
            ValueError: se o payload não pode ser normalizado.
        """
        ...

    @abstractmethod
    def is_relevant_event(self, raw_payload: dict) -> bool:
        """Verifica se o evento do webhook deve ser processado.

        Provedores enviam vários tipos de eventos (status updates,
        delivery receipts, etc.) que não são mensagens de entrada.
        Este método filtra apenas eventos relevantes.

        Args:
            raw_payload: Payload bruto do webhook.

        Returns:
            True se o evento deve ser processado.
        """
        ...
