"""
AnthropicProvider — Implementação concreta de AIProvider para Anthropic.

Camada: infrastructure
Propósito: Implementa a interface AIProvider definida em domain/ai/base_provider.py
           usando o SDK da Anthropic (Claude).
Dependências externas: anthropic
Regra arquitetural: Implementação concreta injetada via Strategy Pattern.
"""
import os
import time

import structlog
from anthropic import AsyncAnthropic

from app.domain.ai.base_provider import AIProvider
from app.domain.ai.schemas import (
    AIProviderError,
    AIRequest,
    AIResponse,
    MessageRole,
)

logger = structlog.get_logger(__name__)

# Custo aproximado por 1M tokens
_PRICING: dict[str, dict[str, float]] = {
    "claude-sonnet-4-6": {"input": 3.00, "output": 15.00},
    "claude-3-5-sonnet-20241022": {"input": 3.00, "output": 15.00},
    "claude-3-haiku-20240307": {"input": 0.25, "output": 1.25},
}


class AnthropicProvider(AIProvider):
    """Provider para Anthropic (Claude Sonnet, Haiku, etc.).

    Adapta a interface AIProvider para o SDK e convenções da Anthropic.
    O system prompt é enviado separadamente (parâmetro 'system'),
    não como mensagem.
    """

    def __init__(self) -> None:
        api_key = os.getenv("ANTHROPIC_API_KEY", "")
        if not api_key:
            logger.warning(
                "anthropic_no_api_key",
                message="ANTHROPIC_API_KEY não configurada",
            )
        self._client = AsyncAnthropic(api_key=api_key)

    def provider_name(self) -> str:
        return "anthropic"

    async def generate_response(
        self,
        request: AIRequest,
    ) -> AIResponse:
        """Gera resposta via Anthropic API.

        A Anthropic trata o system prompt como parâmetro separado,
        não como mensagem no array de messages.
        """
        log = logger.bind(provider="anthropic", model=request.model)

        # Montar mensagens (sem system — vai como parâmetro separado)
        messages = []
        for msg in request.messages:
            if msg.role == MessageRole.SYSTEM:
                continue  # System prompt vai separado
            messages.append(
                {"role": msg.role.value, "content": msg.content}
            )

        start_time = time.monotonic()
        
        kwargs = {
            "model": request.model,
            "max_tokens": request.max_tokens,
            "system": request.system_prompt,
            "messages": messages,
            "temperature": request.temperature,
        }
        
        if request.response_schema:
            kwargs["tools"] = [{
                "name": "business_extraction",
                "description": "Extrair dados de negocio e retornar resposta estruturada",
                "input_schema": request.response_schema,
            }]
            kwargs["tool_choice"] = {"type": "tool", "name": "business_extraction"}

        try:
            response = await self._client.messages.create(**kwargs)
        except Exception as e:
            error_msg = str(e)
            status_code = getattr(e, "status_code", 500)
            log.error(
                "anthropic_request_failed",
                error=error_msg,
                status_code=status_code,
            )
            raise AIProviderError(
                provider="anthropic",
                status_code=status_code,
                message=error_msg,
            ) from e

        latency_ms = int((time.monotonic() - start_time) * 1000)

        # Extrair resposta e dados estruturados
        content = ""
        structured_data = None
        
        for block in response.content:
            if block.type == "text":
                content += block.text
            elif block.type == "tool_use":
                structured_data = block.input

        # Calcular tokens e custo
        input_tokens = response.usage.input_tokens
        output_tokens = response.usage.output_tokens
        tokens_used = input_tokens + output_tokens

        pricing = _PRICING.get(request.model, {"input": 0, "output": 0})
        cost_usd = (
            (input_tokens * pricing["input"] / 1_000_000)
            + (output_tokens * pricing["output"] / 1_000_000)
        )

        log.info(
            "anthropic_response_generated",
            tokens_used=tokens_used,
            cost_usd=round(cost_usd, 6),
            latency_ms=latency_ms,
        )

        return AIResponse(
            content=content,
            provider="anthropic",
            model=request.model,
            tokens_used=tokens_used,
            cost_usd=round(cost_usd, 6),
            latency_ms=latency_ms,
            structured_data=structured_data,
        )
