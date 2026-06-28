"""
AIProvider — Interface abstrata para provedores de LLM.

Camada: domain
Propósito: Isolar o domínio de qualquer SDK de LLM específico.
           O pipeline usa esta interface, nunca implementações concretas.
Dependências externas: abc (stdlib)
Regra arquitetural: Sem imports de OpenAI, Anthropic ou Google SDKs.
                    Implementações concretas ficam em infrastructure/ai_providers/.

Exemplo de uso:
    class OpenAIProvider(AIProvider):
        async def generate_response(self, messages, config):
            ...  # Usa SDK OpenAI aqui
"""
from abc import ABC, abstractmethod

from app.domain.ai.schemas import AIRequest, AIResponse


class AIProvider(ABC):
    """Interface abstrata para provedores de LLM.

    Implementações concretas (OpenAI, Anthropic, Gemini) ficam em
    infrastructure/ai_providers/ e implementam esta interface.

    O pipeline chama generate_response() sem saber qual provedor
    está sendo usado — Strategy Pattern.

    Fallback automático:
    Se o provider principal retornar 429 ou 500, o worker tenta
    o fallback_provider com backoff exponencial (1s, 2s, 4s, 8s).
    """

    @abstractmethod
    async def generate_response(
        self,
        request: AIRequest,
    ) -> AIResponse:
        """Gera resposta usando o LLM.

        Args:
            request: AIRequest com mensagens, config e contexto.

        Returns:
            AIResponse com conteúdo, métricas de uso e metadata.

        Raises:
            AIProviderError: se a chamada ao LLM falhar.
        """
        ...

    @abstractmethod
    def provider_name(self) -> str:
        """Retorna o nome do provedor (ex: 'openai', 'anthropic', 'gemini')."""
        ...
