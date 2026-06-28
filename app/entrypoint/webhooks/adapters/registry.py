"""
AdapterRegistry — Registro de Adapters de webhook por provedor.

Camada: entrypoint
Propósito: Mapeia o nome do provedor (string da URL) para a classe
           Adapter correspondente. Adicionar novo provedor = registrar
           aqui e criar o arquivo do Adapter.
Dependências externas: (nenhuma)
Regra arquitetural: Zero alteração em domínio, workers ou negócio
                    ao adicionar novo provedor.

Exemplo de uso:
    registry = AdapterRegistry()
    adapter = registry.get_adapter("evolution")
    source_key = adapter.extract_source_key(raw_payload)
"""
from app.entrypoint.webhooks.adapters.base import WebhookAdapter
from app.entrypoint.webhooks.adapters.evolution import EvolutionAdapter
from app.entrypoint.webhooks.adapters.kommo import KommoAdapter


class AdapterRegistry:
    """Registro de Adapters de webhook por nome de provedor.

    Mapeamento: provider_name (str) → WebhookAdapter instance.

    Para adicionar um novo provedor:
    1. Criar adapter em entrypoint/webhooks/adapters/novo_provider.py
    2. Registrar aqui no _adapters dict
    3. Nenhuma outra alteração necessária
    """

    def __init__(self) -> None:
        self._adapters: dict[str, WebhookAdapter] = {
            "evolution": EvolutionAdapter(),
            "kommo": KommoAdapter(),
        }

    def get_adapter(self, provider: str) -> WebhookAdapter:
        """Retorna o Adapter para o provedor especificado.

        Args:
            provider: Nome do provedor (ex: 'evolution', 'kommo').
                      Corresponde ao path parameter da rota /webhooks/{provider}.

        Returns:
            Instância do WebhookAdapter correspondente.

        Raises:
            ValueError: se o provedor não está registrado.
        """
        adapter = self._adapters.get(provider.lower())
        if adapter is None:
            available = list(self._adapters.keys())
            raise ValueError(
                f"Provedor '{provider}' não registrado. "
                f"Provedores disponíveis: {available}"
            )
        return adapter

    def list_providers(self) -> list[str]:
        """Lista todos os provedores registrados."""
        return list(self._adapters.keys())

    def register(self, provider: str, adapter: WebhookAdapter) -> None:
        """Registra um novo Adapter.

        Args:
            provider: Nome do provedor.
            adapter: Instância do WebhookAdapter.
        """
        self._adapters[provider.lower()] = adapter


# Singleton global
adapter_registry = AdapterRegistry()
