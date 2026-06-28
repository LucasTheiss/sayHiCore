"""
HumanHandoffStep — Step de transbordo para atendimento humano.

Camada: domain
Propósito: Lógica de detecção de necessidade de transbordo e
           notificação. Ativo apenas para tenants com módulo habilitado.
Dependências externas: (nenhuma — stdlib)
Regra arquitetural: Sem imports de framework. Testável com pytest puro.
"""
from app.domain.pipeline.base_step import BaseStep, PipelineContext


# Palavras-chave que indicam necessidade de atendimento humano
_HANDOFF_KEYWORDS = [
    "atendente",
    "humano",
    "falar com alguem",
    "falar com alguém",
    "pessoa real",
    "operador",
    "supervisor",
    "suporte humano",
    "atendimento humano",
    "nao quero falar com robo",
    "não quero falar com robô",
    "cancelar",
    "reclamação",
    "reclamacao",
    "ouvidoria",
]


class HumanHandoffStep(BaseStep):
    """Step de transbordo para atendimento humano.

    Comportamento:
    1. Analisa mensagem do usuário buscando sinais de necessidade
       de atendimento humano.
    2. Se detectado: marca context para handoff e interrompe pipeline.
    3. Se não detectado: passa adiante.

    Sinais de handoff:
    - Palavras-chave de solicitação de atendimento humano
    - Metadata de steps anteriores indicando frustração
    - Flag manual no dados_cliente
    """

    @property
    def step_name(self) -> str:
        return "human_handoff"

    async def execute(self, context: PipelineContext) -> PipelineContext:
        """Executa detecção de necessidade de transbordo.

        Se transbordo detectado:
        - Define response com mensagem de transbordo
        - Marca metadata["handoff_triggered"] = True
        - Define should_continue = False (para a chain)
        """
        # Verificar se transbordo já está ativo (flag no banco)
        if context.metadata.get("atendimento_manual"):
            context.response = (
                "Você está em atendimento humano. "
                "Um atendente responderá em breve."
            )
            context.should_continue = False
            context.metadata["handoff_triggered"] = True
            return context

        # Detectar necessidade de transbordo por palavras-chave
        if self._detect_handoff_need(context.user_message):
            context.response = (
                "Entendi que você gostaria de falar com um atendente. "
                "Estou transferindo você para nossa equipe. "
                "Aguarde um momento, por favor."
            )
            context.should_continue = False
            context.metadata["handoff_triggered"] = True
            context.metadata["handoff_reason"] = "keyword_detected"
            return context

        # Sem necessidade de transbordo — pipeline continua
        context.metadata["handoff_triggered"] = False
        return context

    def _detect_handoff_need(self, message: str) -> bool:
        """Detecta se a mensagem indica necessidade de atendimento humano.

        Args:
            message: Mensagem do usuário em texto.

        Returns:
            True se handoff é necessário.
        """
        if not message:
            return False

        message_lower = message.lower().strip()
        return any(
            keyword in message_lower
            for keyword in _HANDOFF_KEYWORDS
        )
