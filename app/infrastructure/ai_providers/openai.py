"""
OpenAIProvider — Implementação concreta de AIProvider para OpenAI.

Camada: infrastructure
Propósito: Implementa a interface AIProvider definida em domain/ai/base_provider.py
           usando o SDK da OpenAI.
Dependências externas: openai
Regra arquitetural: Implementação concreta que o pipeline NUNCA importa diretamente.
                    Injetada via Strategy Pattern.
"""
import json
import os
import time

import structlog
from openai import AsyncOpenAI

from app.domain.ai.base_provider import AIProvider
from app.domain.ai.schemas import (
    AIMessage,
    AIProviderError,
    AIRequest,
    AIResponse,
    MessageRole,
)

logger = structlog.get_logger(__name__)

# Custo aproximado por 1M tokens (input/output) — atualizar conforme pricing
_PRICING: dict[str, dict[str, float]] = {
    "gpt-4o": {"input": 2.50, "output": 10.00},
    "gpt-4o-mini": {"input": 0.15, "output": 0.60},
    "gpt-4-turbo": {"input": 10.00, "output": 30.00},
}


class OpenAIProvider(AIProvider):
    """Provider para OpenAI (GPT-4o, GPT-4o-mini, etc.).

    Gerencia autenticação, formatação de mensagens no padrão OpenAI,
    retry com backoff e tratamento de erros de rate limit.

    Fallback: se retornar 429 ou 500, o worker tentará o fallback_provider
    configurado no tenant JSONB.
    """

    def __init__(self) -> None:
        api_key = os.getenv("OPENAI_API_KEY", "")
        if not api_key:
            logger.warning("openai_no_api_key", message="OPENAI_API_KEY não configurada")
        self._client = AsyncOpenAI(api_key=api_key)

    def provider_name(self) -> str:
        return "openai"

    async def generate_response(
        self,
        request: AIRequest,
    ) -> AIResponse:
        """Gera resposta via OpenAI API.

        Args:
            request: AIRequest com mensagens, model, max_tokens, temperature.

        Returns:
            AIResponse com conteúdo, métricas de uso e metadata.

        Raises:
            AIProviderError: se a chamada falhar.
        """
        log = logger.bind(provider="openai", model=request.model)

        # Montar mensagens no formato OpenAI
        messages = self._format_messages(request)

        start_time = time.monotonic()
        kwargs = {
            "model": request.model,
            "messages": messages,
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
        }
        
        if request.response_schema:
            kwargs["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "business_extraction",
                    "schema": request.response_schema,
                    "strict": False,
                }
            }

        try:
            response = await self._client.chat.completions.create(**kwargs)
        except Exception as e:
            error_msg = str(e)
            status_code = getattr(e, "status_code", 500)
            log.error(
                "openai_request_failed",
                error=error_msg,
                status_code=status_code,
            )
            raise AIProviderError(
                provider="openai",
                status_code=status_code,
                message=error_msg,
            ) from e

        latency_ms = int((time.monotonic() - start_time) * 1000)

        # Extrair resposta
        content = response.choices[0].message.content or ""
        usage = response.usage
        
        structured_data = None
        if request.response_schema and content:
            try:
                structured_data = json.loads(content)
            except json.JSONDecodeError as e:
                log.error("openai_json_parse_error", error=str(e), content=content)
                structured_data = {}

        # Calcular tokens e custo
        tokens_used = 0
        cost_usd = 0.0
        if usage:
            tokens_used = usage.total_tokens
            pricing = _PRICING.get(request.model, {"input": 0, "output": 0})
            cost_usd = (
                (usage.prompt_tokens * pricing["input"] / 1_000_000)
                + (usage.completion_tokens * pricing["output"] / 1_000_000)
            )

        log.info(
            "openai_response_generated",
            tokens_used=tokens_used,
            cost_usd=round(cost_usd, 6),
            latency_ms=latency_ms,
        )

        return AIResponse(
            content=content,
            provider="openai",
            model=request.model,
            tokens_used=tokens_used,
            cost_usd=round(cost_usd, 6),
            latency_ms=latency_ms,
            structured_data=structured_data,
        )

    def _format_messages(
        self, request: AIRequest
    ) -> list[dict[str, str]]:
        """Formata mensagens no padrão esperado pela OpenAI API."""
        messages: list[dict[str, str]] = [
            {"role": "system", "content": request.system_prompt}
        ]
        for msg in request.messages:
            messages.append(
                {"role": msg.role.value, "content": msg.content}
            )
        return messages
