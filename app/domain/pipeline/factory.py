"""
PipelineFactory — Montagem dinâmica do pipeline em runtime.

Camada: domain
Propósito: Recebe o tenant_id e o JSONB de configuração do tenant.
           Instancia os Steps ativos na ordem definida pelo JSONB
           e retorna a chain pronta para execução.
Dependências externas: (nenhuma — stdlib)
Regra arquitetural: Sem imports de framework. O worker nunca sabe
                    quais módulos estão ativos — a decisão é baseada
                    nos active_modules do JSONB.

Exemplo de uso:
    factory = PipelineFactory()
    steps = factory.create_pipeline(tenant_config)
    for step in steps:
        context = await step.execute(context)
        if not context.should_continue:
            break
"""
import structlog

from app.domain.pipeline.base_step import BaseStep, PipelineContext
from app.domain.pipeline.steps.welcome import WelcomeStep
from app.domain.pipeline.steps.ai_chat import AIChatStep
from app.domain.pipeline.steps.human_handoff import HumanHandoffStep
from app.domain.tenant.config import TenantConfig

logger = structlog.get_logger(__name__)

# Registry de Steps disponíveis: nome → classe
_STEP_REGISTRY: dict[str, type[BaseStep]] = {
    "welcome": WelcomeStep,
    "ai_chat": AIChatStep,
    "human_handoff": HumanHandoffStep,
}


class PipelineFactory:
    """Factory para montagem dinâmica do pipeline de atendimento.

    Factory Pattern: lê os active_modules do JSONB e monta a chain
    em memória. Steps não contratados simplesmente não são adicionados.

    Para adicionar um novo Step:
    1. Criar classe em domain/pipeline/steps/
    2. Registrar no _STEP_REGISTRY acima
    3. Nenhuma outra alteração necessária

    Testabilidade da chain dinâmica:
    - Configuração mínima (nenhum step ativo)
    - Configuração máxima (todos os steps ativos)
    - AI desabilitada
    - Fallback habilitado
    - Cenários limite
    """

    def create_pipeline(
        self,
        tenant_config: TenantConfig,
    ) -> list[BaseStep]:
        """Cria a lista ordenada de Steps ativos para o tenant.

        Lê active_modules do JSONB e instancia apenas os Steps
        que o tenant contratou, na ordem definida por pipeline.steps.

        Args:
            tenant_config: Configuração validada do tenant.

        Returns:
            Lista de BaseStep instanciados na ordem do pipeline.
        """
        active_steps = tenant_config.get_active_steps()
        pipeline: list[BaseStep] = []

        for step_name in active_steps:
            step_class = _STEP_REGISTRY.get(step_name)
            if step_class is None:
                logger.warning(
                    "pipeline_step_not_found",
                    step_name=step_name,
                    available=list(_STEP_REGISTRY.keys()),
                )
                continue
            pipeline.append(step_class())

        logger.info(
            "pipeline_created",
            steps=[s.step_name for s in pipeline],
            total_steps=len(pipeline),
        )

        return pipeline

    async def execute_pipeline(
        self,
        pipeline: list[BaseStep],
        context: PipelineContext,
    ) -> PipelineContext:
        """Executa a chain de Steps sequencialmente.

        Cada Step recebe o context, processa, e retorna o context
        possivelmente modificado. Se should_continue=False, a chain para.

        Args:
            pipeline: Lista de Steps a executar.
            context: PipelineContext inicial.

        Returns:
            PipelineContext final com response preenchida.
        """
        for step in pipeline:
            log = logger.bind(
                step=step.step_name,
                correlation_id=str(context.correlation_id),
            )

            try:
                log.info("step_executing")
                context = await step.execute(context)
                log.info(
                    "step_completed",
                    should_continue=context.should_continue,
                )
            except Exception as e:
                log.error(
                    "step_failed",
                    error=str(e),
                    error_type=type(e).__name__,
                )
                # Se um step falha, marcar no metadata mas não parar
                context.metadata[f"{step.step_name}_error"] = str(e)
                continue

            if not context.should_continue:
                log.info("pipeline_stopped", reason="should_continue=False")
                break

        return context

    @staticmethod
    def register_step(name: str, step_class: type[BaseStep]) -> None:
        """Registra um novo tipo de Step no registry.

        Args:
            name: Nome do step (deve corresponder ao active_modules).
            step_class: Classe do Step (deve herdar de BaseStep).
        """
        _STEP_REGISTRY[name] = step_class
