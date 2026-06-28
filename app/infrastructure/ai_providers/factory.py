"""
AIProviderFactory — Factory para resolução de provedores de IA.

Camada: infrastructure
Propósito: Instanciar provedores concretos (OpenAI, Anthropic, Gemini) 
           com base no nome configurado. Centraliza o mapeamento e a
           resolução dos providers concretos de LLM.
"""
from app.domain.ai.base_provider import AIProvider
from app.infrastructure.ai_providers.openai import OpenAIProvider
from app.infrastructure.ai_providers.anthropic import AnthropicProvider
from app.infrastructure.ai_providers.gemini import GeminiProvider


class AIProviderFactory:
    """Factory para instanciar provedores de IA."""

    @staticmethod
    def get_provider(provider_name: str) -> AIProvider:
        """Instancia e retorna o provedor correspondente ao nome fornecido.

        Args:
            provider_name: Nome do provedor (ex: 'openai', 'anthropic', 'gemini').

        Returns:
            Instância que implementa a interface AIProvider.

        Raises:
            ValueError: Caso o nome do provedor seja desconhecido.
        """
        name = provider_name.lower().strip()
        if name == "openai":
            return OpenAIProvider()
        elif name == "anthropic":
            return AnthropicProvider()
        elif name in ("gemini", "google"):
            return GeminiProvider()
        else:
            raise ValueError(f"Provedor de IA desconhecido: {provider_name}")
