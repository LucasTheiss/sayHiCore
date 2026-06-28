"""
Tenant Schemas — Modelos Pydantic do JSONB de configuração do tenant.

Camada: domain
Propósito: Definir a estrutura válida do campo config JSONB da tabela tenants.
           TenantConfigSchema é a ÚNICA fonte de verdade para a estrutura do JSONB.
Dependências externas: pydantic (permitido no domain)
Regra arquitetural: Sem imports de FastAPI, Celery, SQLAlchemy ou Redis.
                    Apenas stdlib Python e Pydantic.

Exemplo de JSONB válido:
    {
        "schema_version": 2,
        "pipeline": {
            "steps": ["welcome", "ai_chat", "human_handoff"],
            "active_modules": {"welcome": true, "ai_chat": true}
        },
        "ai": {"provider": "openai", "model": "gpt-4o"},
        "session": {"ttl_minutes": 30}
    }
"""
from pydantic import BaseModel, Field


class DataExtractionField(BaseModel):
    """Definição de um campo de dados a ser extraído do lead."""

    name: str = Field(
        ...,
        description="Nome do campo em formato de variável (ex: orcamento, cidade)",
    )
    description: str = Field(
        ...,
        description="Instrução para a IA de como extrair este dado (ex: Orçamento em R$ informado pelo cliente)",
    )
    type: str = Field(
        default="string",
        description="Tipo de dado: string, number, boolean",
    )


class PhaseConfig(BaseModel):
    """Configuração de uma fase de atendimento (ex: qualificacao, fechamento)."""
    nome: str = Field(..., description="Nome do estado/fase")
    objetivo: str = Field(..., description="Instruções para o LLM nesta fase")

class ActionConfig(BaseModel):
    """Ações a serem executadas ao atingir uma determinada fase."""
    desativar_ia: bool = Field(
        default=False, 
        description="Se verdadeiro, desliga o atendimento automático da IA"
    )
    notificar_canal: str | None = Field(
        default=None,
        description="ID ou nome do canal de alerta a ser acionado (ex: email, webhook)"
    )

class LostSaleConfig(BaseModel):
    """Configuração global de venda perdida."""
    condicao: str = Field(
        default="O cliente não demonstrou interesse, achou caro demais ou encerrou o assunto.",
        description="Condição semântica que classifica como venda perdida"
    )
    mensagem_reversao: str | None = Field(
        default=None,
        description="Mensagem opcional de encerramento amigável"
    )

class BusinessStrategyConfig(BaseModel):
    """Configuração da estratégia de negócio e máquina de estados do tenant."""

    fases: list[PhaseConfig] = Field(
        default_factory=lambda: [
            PhaseConfig(
                nome="atendimento", 
                objetivo="Atenda o cliente com educação e presteza."
            )
        ],
        description="Lista de fases que a conversa pode assumir",
    )
    venda_perdida: LostSaleConfig = Field(
        default_factory=LostSaleConfig,
        description="Regras dinâmicas para classificar venda perdida"
    )
    acoes_de_fase: dict[str, ActionConfig] = Field(
        default_factory=dict,
        description="Mapeamento do nome da fase para as ações que ela engatilha (ex: {'fechamento': ActionConfig(...)})"
    )
    campos_extracao: list[DataExtractionField] = Field(
        default_factory=list,
        description="Campos importantes que a IA deve extrair durante a conversa",
    )


class PipelineConfig(BaseModel):
    """Configuração do pipeline de atendimento.

    steps: ordem de execução dos Steps.
    active_modules: quais Steps estão habilitados para o tenant.
    Steps não listados em active_modules ou com valor False são omitidos.
    """

    steps: list[str] = Field(
        default=["welcome", "ai_chat", "human_handoff"],
        description="Ordem de execução dos steps do pipeline",
    )
    active_modules: dict[str, bool] = Field(
        default={
            "welcome": True,
            "ai_chat": True,
            "human_handoff": True,
        },
        description="Módulos ativos para o tenant. Chave=nome do step, valor=ativo/inativo",
    )


class AIConfig(BaseModel):
    """Configuração de IA do tenant.

    provider/model: provedor principal de LLM.
    fallback_provider/fallback_model: provedor de fallback para erros 429/500.
    system_prompt: prompt de sistema personalizado do tenant.
    """

    provider: str = Field(
        default="openai",
        description="Provedor principal de LLM: openai, anthropic, gemini",
    )
    model: str = Field(
        default="gpt-4o",
        description="Modelo do provedor principal",
    )
    fallback_provider: str | None = Field(
        default="anthropic",
        description="Provedor de fallback para erros 429/500",
    )
    fallback_model: str | None = Field(
        default="claude-sonnet-4-6",
        description="Modelo do provedor de fallback",
    )
    system_prompt: str = Field(
        default="Você é um assistente de atendimento.",
        description="Prompt de sistema personalizado do tenant",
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
        description="Temperatura de geração (0=determinístico, 2=criativo)",
    )


class SessionConfig(BaseModel):
    """Configuração de sessão conversacional do tenant.

    ttl_minutes: tempo de inatividade antes da sessão expirar.
    max_history_turns: número máximo de turnos mantidos no contexto.
    save_summary_on_expiry: se True, gera resumo via LLM ao expirar.
    """

    ttl_minutes: int = Field(
        default=30,
        ge=1,
        le=1440,
        description="Minutos de inatividade antes da sessão expirar",
    )
    max_history_turns: int = Field(
        default=20,
        ge=1,
        le=100,
        description="Máximo de turnos de conversa mantidos no contexto",
    )
    save_summary_on_expiry: bool = Field(
        default=False,
        description="Se True, gera resumo via LLM quando a sessão expira",
    )


class ChannelConfig(BaseModel):
    """Configuração de um canal de comunicação."""

    enabled: bool = Field(
        default=True,
        description="Se o canal está habilitado para o tenant",
    )
    credentials: dict[str, str] = Field(
        default_factory=dict,
        description="Credenciais e chaves de API necessárias para o canal (ex: tokens, base_urls)",
    )


class ChannelsConfig(BaseModel):
    """Configuração de todos os canais de comunicação do tenant."""

    whatsapp: ChannelConfig = Field(default_factory=ChannelConfig)
    kommo: ChannelConfig = Field(
        default_factory=lambda: ChannelConfig(enabled=False)
    )


class TenantConfigSchema(BaseModel):
    """Schema completo do JSONB de configuração do tenant.

    Esta é a ÚNICA fonte de verdade para a estrutura válida do config JSONB.

    Versionamento:
    - schema_version é obrigatório
    - Toda alteração estrutural incrementa a versão
    - Campos opcionais com default: retrocompatível automaticamente
    - Campos obrigatórios novos: requerem migração de dados antes do deploy

    Uso:
        config = TenantConfigSchema.model_validate(tenant.config)
    """

    schema_version: int = Field(
        default=1,
        ge=1,
        description="Versão do schema JSONB. Incrementar a cada mudança estrutural.",
    )
    pipeline: PipelineConfig = Field(default_factory=PipelineConfig)
    strategy: BusinessStrategyConfig = Field(default_factory=BusinessStrategyConfig)
    ai: AIConfig = Field(default_factory=AIConfig)
    session: SessionConfig = Field(default_factory=SessionConfig)
    channels: ChannelsConfig = Field(default_factory=ChannelsConfig)
