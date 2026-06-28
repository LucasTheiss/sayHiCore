"""
AIChatStep — Step de atendimento por IA.

Camada: domain
Propósito: Chama a interface AIProvider para gerar resposta.
           Monta o contexto conversacional e gera a resposta.
           Ativo apenas para tenants com módulo ai_chat habilitado.
Dependências externas: (nenhuma — stdlib)
Regra arquitetural: Chama AIProvider (interface do domínio),
                    NUNCA implementação concreta de SDK.

Exemplo:
    step = AIChatStep()
    context = await step.execute(context)
    # context.response agora tem a resposta da IA
"""
from app.domain.ai.schemas import AIMessage, AIRequest, AIResponse, MessageRole
from app.domain.pipeline.base_step import BaseStep, PipelineContext, StepError


class AIChatStep(BaseStep):
    """Step de atendimento por IA do pipeline.

    Comportamento:
    1. Verifica se ai_provider está injetado no contexto
    2. Monta AIRequest com histórico de mensagens
    3. Chama ai_provider.generate_response()
    4. Preenche context.response e métricas de uso

    Métricas de billing são registradas no contexto:
    - tokens_used, cost_usd, latency_ms, ai_provider_name
    """

    @property
    def step_name(self) -> str:
        return "ai_chat"

    async def execute(self, context: PipelineContext) -> PipelineContext:
        """Executa atendimento por IA.

        Raises:
            StepError: se ai_provider não está injetado ou se a
                       chamada ao LLM falha.
        """
        # Verificar se provider está disponível
        if context.ai_provider is None:
            raise StepError(
                self.step_name,
                "AIProvider não injetado no contexto. "
                "Verifique a configuração do tenant.",
            )

        if context.tenant_config is None:
            raise StepError(
                self.step_name,
                "TenantConfig não disponível no contexto.",
            )

        ai_config = context.tenant_config.get_ai_config()

        # Montar histórico de mensagens para o LLM
        messages = self._build_messages(context)

        # Construir schema de resposta estruturada baseado na estratégia
        response_schema = self._build_response_schema(context)

        # Criar request
        request = AIRequest(
            messages=messages,
            system_prompt=ai_config.system_prompt,
            model=ai_config.model,
            max_tokens=ai_config.max_tokens,
            temperature=ai_config.temperature,
            response_schema=response_schema,
        )

        # Chamar LLM
        try:
            response: AIResponse = await context.ai_provider.generate_response(
                request
            )
        except Exception as e:
            raise StepError(
                self.step_name,
                f"Falha ao gerar resposta: {str(e)}",
            ) from e

        # Preencher resultado no contexto
        if response.structured_data:
            context.response = response.structured_data.get("resposta_usuario", response.content)
            context.metadata["extracted_data"] = {
                "etapa_atual": response.structured_data.get("etapa_atual"),
                "dados_extraidos": response.structured_data.get("dados_extraidos", {}),
            }
        else:
            context.response = response.content
            
        context.ai_provider_name = response.provider
        context.tokens_used = response.tokens_used
        context.cost_usd = response.cost_usd
        context.latency_ms = response.latency_ms

        return context

    def _build_messages(self, context: PipelineContext) -> list[AIMessage]:
        """Constrói a lista de mensagens para envio ao LLM.

        Inclui:
        1. Resumo da sessão anterior (se disponível)
        2. Histórico de mensagens da sessão ativa
        3. Mensagem atual do usuário

        Args:
            context: PipelineContext com sessão e mensagem atual.

        Returns:
            Lista de AIMessage para envio ao LLM.
        """
        messages: list[AIMessage] = []

        # Resumo da sessão anterior como contexto
        if (
            context.session is not None
            and context.session.summary
        ):
            messages.append(
                AIMessage(
                    role=MessageRole.SYSTEM,
                    content=(
                        f"Resumo da conversa anterior: "
                        f"{context.session.summary}"
                    ),
                )
            )

        # Histórico da sessão ativa
        if context.session is not None:
            max_turns = 20
            if context.tenant_config is not None:
                max_turns = context.tenant_config.session.max_history_turns

            for msg in context.session.get_recent_messages(max_turns):
                role = MessageRole.USER if msg.role == "user" else MessageRole.ASSISTANT
                messages.append(
                    AIMessage(role=role, content=msg.content)
                )
                
        # Dados do Lead (dados_negocio extraídos até agora)
        etapa_atual = None
        if context.lead_data:
            import json
            etapa_atual = context.lead_data.get("etapa_atual")
            lead_context = (
                f"=== DADOS DO LEAD ATUAIS ===\n"
                f"Nome/Contato: {context.sender_name or context.sender_id}\n"
                f"Informações de Negócio:\n"
                f"{json.dumps(context.lead_data, ensure_ascii=False, indent=2)}\n"
                f"=============================\n"
                f"Use as informações acima para personalizar seu atendimento e não repita perguntas."
            )
            messages.append(
                AIMessage(
                    role=MessageRole.SYSTEM,
                    content=lead_context
                )
            )
            
        # Máquina de Estados: Injetar objetivo da fase atual e regra de venda perdida
        if context.tenant_config:
            strategy = context.tenant_config.strategy
            fase_atual = None
            
            # Encontrar a fase atual
            if etapa_atual:
                fase_atual = next((f for f in strategy.fases if f.nome == etapa_atual), None)
            if fase_atual is None and strategy.fases:
                fase_atual = strategy.fases[0]
                
            state_machine_instructions = "=== DIRETRIZES DA FASE ATUAL ===\n"
            if fase_atual:
                state_machine_instructions += f"Você está na fase: '{fase_atual.nome}'.\n"
                state_machine_instructions += f"SEU OBJETIVO NESSA FASE:\n{fase_atual.objetivo}\n\n"
            
            # Regra de venda perdida (global)
            if strategy.venda_perdida:
                state_machine_instructions += (
                    f"REGRA DE VENDA PERDIDA:\n"
                    f"Avalie a todo momento se a condição de venda perdida foi atingida.\n"
                    f"Condição: '{strategy.venda_perdida.condicao}'\n"
                    f"Se a condição for verdadeira, classifique a próxima etapa_atual como 'venda_perdida'."
                )
                if strategy.venda_perdida.mensagem_reversao:
                    state_machine_instructions += f"\nE inclua na resposta: '{strategy.venda_perdida.mensagem_reversao}'"
            
            messages.append(
                AIMessage(role=MessageRole.SYSTEM, content=state_machine_instructions)
            )

        # Mensagem atual do usuário
        messages.append(
            AIMessage(
                role=MessageRole.USER,
                content=context.user_message,
            )
        )

        return messages

    def _build_response_schema(self, context: PipelineContext) -> dict | None:
        """Constrói o JSON Schema para extração de dados baseado na estratégia."""
        if not context.tenant_config:
            return None
            
        strategy = context.tenant_config.strategy
        if not strategy.fases and not strategy.campos_extracao:
            return None
            
        props: dict = {
            "resposta_usuario": {
                "type": "string",
                "description": "A resposta em linguagem natural para enviar ao lead.",
            }
        }
        required = ["resposta_usuario"]
        
        nomes_fases = [f.nome for f in strategy.fases]
        if "venda_perdida" not in nomes_fases:
            nomes_fases.append("venda_perdida")
            
        if nomes_fases:
            props["etapa_atual"] = {
                "type": "string",
                "enum": nomes_fases,
                "description": "Em qual etapa da estratégia a conversa está no momento. O LLM deve transitar as etapas sozinho baseado na conversa.",
            }
            required.append("etapa_atual")
            
        if strategy.campos_extracao:
            campos_props = {}
            for campo in strategy.campos_extracao:
                campos_props[campo.name] = {
                    "type": campo.type,
                    "description": campo.description,
                }
            props["dados_extraidos"] = {
                "type": "object",
                "properties": campos_props,
                "description": "Informações de negócio extraídas.",
                "additionalProperties": False,
            }
            required.append("dados_extraidos")
            
        return {
            "type": "object",
            "properties": props,
            "required": required,
            "additionalProperties": False,
        }
