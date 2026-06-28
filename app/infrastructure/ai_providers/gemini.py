"""
GeminiProvider — Implementação concreta de AIProvider para Google Gemini.

Camada: infrastructure
Propósito: Implementa a interface AIProvider definida em domain/ai/base_provider.py
           usando o SDK do Google Gemini.
Dependências externas: google-genai
Regra arquitetural: Implementação concreta injetada via Strategy Pattern.
"""
import json
import os
import time

import structlog
from google import genai
from google.genai import types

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
    "gemini-2.0-flash": {"input": 0.075, "output": 0.30},
    "gemini-1.5-pro": {"input": 1.25, "output": 5.00},
    "gemini-1.5-flash": {"input": 0.075, "output": 0.30},
}


class GeminiProvider(AIProvider):
    """Provider para Google Gemini (Gemini 2.0 Flash, 1.5 Pro, etc.).

    Adapta a interface AIProvider para o SDK do Google Gemini.
    """

    def __init__(self) -> None:
        api_key = os.getenv("GOOGLE_API_KEY", "")
        if not api_key:
            logger.warning(
                "gemini_no_api_key",
                message="GOOGLE_API_KEY não configurada",
            )
        self._client = genai.Client(api_key=api_key)

    def provider_name(self) -> str:
        return "gemini"

    async def generate_response(
        self,
        request: AIRequest,
    ) -> AIResponse:
        """Gera resposta via Google Gemini API."""
        log = logger.bind(provider="gemini", model=request.model)

        # Montar conteúdo para o Gemini
        contents = []
        for msg in request.messages:
            if msg.role == MessageRole.SYSTEM:
                continue
            role = "user" if msg.role == MessageRole.USER else "model"
            contents.append(
                types.Content(
                    role=role,
                    parts=[types.Part.from_text(text=msg.content)],
                )
            )

        start_time = time.monotonic()
        
        config = types.GenerateContentConfig(
            system_instruction=request.system_prompt,
            max_output_tokens=request.max_tokens,
            temperature=request.temperature,
        )
        
        if request.response_schema:
            config.response_mime_type = "application/json"
            config.response_schema = request.response_schema

        try:
            response = await self._client.aio.models.generate_content(
                model=request.model,
                contents=contents,
                config=config,
            )
        except Exception as e:
            error_msg = str(e)
            status_code = getattr(e, "code", 500)
            log.error(
                "gemini_request_failed",
                error=error_msg,
                status_code=status_code,
            )
            raise AIProviderError(
                provider="gemini",
                status_code=status_code if isinstance(status_code, int) else 500,
                message=error_msg,
            ) from e

        latency_ms = int((time.monotonic() - start_time) * 1000)

        # Extrair resposta
        content = response.text or ""
        
        structured_data = None
        if request.response_schema and content:
            try:
                structured_data = json.loads(content)
            except json.JSONDecodeError as e:
                log.error("gemini_json_parse_error", error=str(e), content=content)
                structured_data = {}

        # Calcular tokens e custo
        tokens_used = 0
        cost_usd = 0.0
        if response.usage_metadata:
            input_tokens = response.usage_metadata.prompt_token_count or 0
            output_tokens = response.usage_metadata.candidates_token_count or 0
            tokens_used = input_tokens + output_tokens

            pricing = _PRICING.get(request.model, {"input": 0, "output": 0})
            cost_usd = (
                (input_tokens * pricing["input"] / 1_000_000)
                + (output_tokens * pricing["output"] / 1_000_000)
            )

        log.info(
            "gemini_response_generated",
            tokens_used=tokens_used,
            cost_usd=round(cost_usd, 6),
            latency_ms=latency_ms,
        )

        return AIResponse(
            content=content,
            provider="gemini",
            model=request.model,
            tokens_used=tokens_used,
            cost_usd=round(cost_usd, 6),
            latency_ms=latency_ms,
            structured_data=structured_data,
        )
