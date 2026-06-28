"""
BaseStep — Interface abstrata e PipelineContext para Steps do pipeline.

Camada: domain
Propósito: Definir a interface da Chain of Responsibility.
           Todos os Steps herdam de BaseStep. PipelineContext é o
           objeto que flui pela chain, sendo enriquecido por cada Step.
Dependências externas: (nenhuma — stdlib + pydantic)
Regra arquitetural: Sem imports de FastAPI, Celery, SQLAlchemy ou Redis.
                    Steps não contratados simplesmente não são adicionados
                    à chain — sem condicionais espalhados.

Exemplo de uso:
    class WelcomeStep(BaseStep):
        async def execute(self, context: PipelineContext) -> PipelineContext:
            context.response = "Bem-vindo!"
            return context
"""
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from app.domain.ai.base_provider import AIProvider
from app.domain.conversation.schemas import SessionContext
from app.domain.tenant.config import TenantConfig


@dataclass
class PipelineContext:
    """Contexto que flui pela chain de Steps.

    Cada Step lê e enriquece este objeto. O PipelineContext
    carrega tudo que os Steps precisam para processar a mensagem.

    Campos:
        tenant_id: UUID do tenant.
        correlation_id: UUID para rastreabilidade.
        message_id: ID original da mensagem.
        sender_id: Identificador do remetente.
        sender_name: Nome do remetente (se disponível).
        channel: Canal de origem.
        content_type: Tipo de conteúdo (text, audio, etc.).
        user_message: Mensagem do lead.
        tenant_config: Configuração validada do tenant.
        session: Contexto de sessão conversacional.
        ai_provider: Provider de LLM injetado.
        response: Resposta gerada (preenchida pelo pipeline).
        metadata: Dados adicionais para comunicação entre Steps.
        should_continue: Flag para interromper a chain.
        ai_provider_name: Nome do provider que gerou a resposta.
        tokens_used: Tokens consumidos na geração.
        cost_usd: Custo USD da geração.
        latency_ms: Latência da geração em ms.
    """

    # Dados da mensagem
    tenant_id: uuid.UUID
    correlation_id: uuid.UUID
    message_id: str
    sender_id: str
    channel: str
    user_message: str
    content_type: str = "text"
    sender_name: str | None = None

    # Configuração e contexto
    tenant_config: TenantConfig | None = None
    session: SessionContext | None = None
    ai_provider: AIProvider | None = None
    lead_data: dict | None = None

    # Resultado do pipeline
    response: str | None = None
    should_continue: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)

    # Métricas de IA (preenchidas pelo AIChatStep)
    ai_provider_name: str | None = None
    tokens_used: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0


class BaseStep(ABC):
    """Interface abstrata para Steps do pipeline.

    Chain of Responsibility: cada Step implementa execute()
    que recebe PipelineContext e retorna PipelineContext.

    Steps não contratados pelo tenant NÃO são adicionados à chain
    pela PipelineFactory — sem ifs espalhados.

    Regras:
    - execute() deve sempre retornar o context (modificado ou não).
    - Se should_continue=False, a chain para.
    - Cada Step deve ter teste unitário em tests/unit/domain/pipeline/.
    """

    @abstractmethod
    async def execute(self, context: PipelineContext) -> PipelineContext:
        """Executa a lógica do Step.

        Args:
            context: PipelineContext com dados da mensagem, sessão, config.

        Returns:
            PipelineContext atualizado (possivelmente com response preenchida).

        Raises:
            StepError: se a execução falhar (não interrompe a chain automaticamente).
        """
        ...

    @property
    @abstractmethod
    def step_name(self) -> str:
        """Nome do step para logging e identificação."""
        ...


class StepError(Exception):
    """Exceção para erros em Steps do pipeline.

    Attributes:
        step_name: Nome do Step que falhou.
        message: Descrição do erro.
    """

    def __init__(self, step_name: str, message: str) -> None:
        self.step_name = step_name
        super().__init__(f"[{step_name}] {message}")
