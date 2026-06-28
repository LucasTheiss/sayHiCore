"""
AI Schemas — Modelos Pydantic internos para comunicação com LLMs.

Camada: domain
Propósito: Schemas usados pelo domínio para comunicar com os providers
           sem acoplar a contratos externos (OpenAI, Anthropic, etc.).
Dependências externas: pydantic (permitido no domain)
Regra arquitetural: Sem imports de SDKs de LLM. Apenas stdlib + Pydantic.
"""
from enum import Enum

from pydantic import BaseModel, Field


class MessageRole(str, Enum):
    """Papéis de mensagem no contexto conversacional."""

    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


class AIMessage(BaseModel):
    """Mensagem individual no contexto conversacional.

    Representa um turno de conversa entre o sistema, o usuário
    e o assistente. Usado para construir o histórico enviado ao LLM.
    """

    role: MessageRole = Field(
        ...,
        description="Papel da mensagem: system, user, assistant",
    )
    content: str = Field(
        ...,
        description="Conteúdo textual da mensagem",
    )


class AIRequest(BaseModel):
    """Request para o provedor de LLM.

    Contém tudo que o provider precisa para gerar uma resposta:
    mensagens do histórico, system prompt, parâmetros de geração.
    """

    messages: list[AIMessage] = Field(
        ...,
        description="Histórico de mensagens para contexto",
    )
    system_prompt: str = Field(
        default="Você é um assistente de atendimento.",
        description="Prompt de sistema do tenant",
    )
    model: str = Field(
        default="gpt-4o",
        description="Modelo do LLM a usar",
    )
    max_tokens: int = Field(
        default=1024,
        ge=1,
        le=32768,
        description="Máximo de tokens na resposta",
    )
    temperature: float = Field(
        default=0.7,
        ge=0.0,
        le=2.0,
        description="Temperatura de geração",
    )
    response_schema: dict | None = Field(
        default=None,
        description="JSON Schema opcional para forçar a IA a retornar dados estruturados",
    )


class AIResponse(BaseModel):
    """Resposta do provedor de LLM.

    Inclui o conteúdo gerado e métricas de uso para billing.
    Os campos tokens_used, cost_usd e latency_ms são obrigatórios
    para cálculo de custo real por tenant.
    """

    content: str = Field(
        ...,
        description="Texto gerado pelo LLM",
    )
    provider: str = Field(
        ...,
        description="Nome do provedor que gerou: openai, anthropic, gemini",
    )
    model: str = Field(
        ...,
        description="Modelo usado na geração",
    )
    tokens_used: int = Field(
        default=0,
        ge=0,
        description="Total de tokens consumidos (input + output)",
    )
    cost_usd: float = Field(
        default=0.0,
        ge=0.0,
        description="Custo em USD desta interação",
    )
    latency_ms: int = Field(
        default=0,
        ge=0,
        description="Latência em milissegundos da geração",
    )
    structured_data: dict | None = Field(
        default=None,
        description="Dados estruturados extraídos pela IA com base no response_schema",
    )


class AIProviderError(Exception):
    """Exceção para erros de provedores de LLM.

    Attributes:
        provider: Nome do provedor que falhou.
        status_code: Código HTTP retornado (429, 500, etc.).
        message: Mensagem de erro.
        is_retryable: Se o erro permite retry (429, 500, 503).
    """

    def __init__(
        self,
        provider: str,
        status_code: int,
        message: str,
    ) -> None:
        self.provider = provider
        self.status_code = status_code
        self.is_retryable = status_code in (429, 500, 502, 503)
        super().__init__(
            f"[{provider}] HTTP {status_code}: {message}"
        )
