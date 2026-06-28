"""
WelcomeStep — Step de boas-vindas e identificação do lead.

Camada: domain
Propósito: Lógica de primeira mensagem. Identifica se é um novo lead
           e pode enviar mensagem de boas-vindas personalizada.
           Ativo apenas para tenants com módulo welcome habilitado.
Dependências externas: (nenhuma — stdlib)
Regra arquitetural: Sem imports de framework. Testável com pytest puro.
"""
from app.domain.pipeline.base_step import BaseStep, PipelineContext


class WelcomeStep(BaseStep):
    """Step de boas-vindas do pipeline de atendimento.

    Comportamento:
    - Se é nova sessão (is_new_session=True): marca para gerar
      mensagem de boas-vindas.
    - Se já é sessão existente: passa adiante sem modificar.

    O welcome pode ser customizado pelo tenant via system_prompt
    ou metadata específica no JSONB de config.
    """

    @property
    def step_name(self) -> str:
        return "welcome"

    async def execute(self, context: PipelineContext) -> PipelineContext:
        """Executa lógica de boas-vindas.

        Se a sessão é nova:
        - Marca metadata com welcome_triggered=True
        - Se não houver próximo step de IA, define response com
          mensagem padrão de boas-vindas

        Se a sessão já existe:
        - Passa adiante sem modificar
        """
        if context.session is None:
            return context

        if context.session.is_new_session:
            context.metadata["welcome_triggered"] = True
            context.metadata["is_first_contact"] = True

            # Se o tenant não tem ai_chat ativo, fornecer resposta padrão
            if context.tenant_config is not None:
                active_steps = context.tenant_config.get_active_steps()
                if "ai_chat" not in active_steps:
                    context.response = (
                        "Olá! Bem-vindo. Em breve um atendente "
                        "estará disponível para ajudá-lo."
                    )
        else:
            context.metadata["welcome_triggered"] = False

        return context
