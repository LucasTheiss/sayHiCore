"""
TenantConfig — Validação e parsing do JSONB de configuração.

Camada: domain
Propósito: Ler e validar o JSONB de configuração do tenant.
           Aplica defaults para campos ausentes, garantindo
           retrocompatibilidade com schema_versions anteriores.
Dependências externas: pydantic (permitido no domain)
Regra arquitetural: Sem imports de FastAPI, Celery, SQLAlchemy ou Redis.
                    Implementa a validação definida em domain/tenant/schemas.py.

Exemplo de uso:
    config = TenantConfig.from_jsonb(tenant_jsonb)
    active_steps = config.get_active_steps()
    ai_config = config.get_ai_config()
"""
from app.domain.tenant.schemas import (
    TenantConfigSchema,
    PipelineConfig,
    BusinessStrategyConfig,
    AIConfig,
    SessionConfig,
)


class TenantConfig:
    """Wrapper de configuração do tenant com lógica de validação.

    Valida o JSONB, aplica defaults e fornece métodos de acesso
    convenientes para as partes mais usadas da configuração.

    Parâmetros:
        config_data: Dict raw do JSONB de configuração do tenant.

    Exceções:
        pydantic.ValidationError: se o JSONB não passar na validação.

    Regra arquitetural: Implementa a interface definida nos docs,
    seção "TenantConfig (Pydantic) é a única fonte de verdade".
    """

    def __init__(self, config_data: dict) -> None:
        self._schema = TenantConfigSchema.model_validate(config_data)

    @classmethod
    def from_jsonb(cls, config_data: dict) -> "TenantConfig":
        """Cria TenantConfig a partir de um JSONB do banco.

        Args:
            config_data: Dict do campo config da tabela tenants.

        Returns:
            TenantConfig validado e com defaults aplicados.

        Raises:
            pydantic.ValidationError: se a estrutura for inválida.
        """
        return cls(config_data)

    @property
    def schema_version(self) -> int:
        """Versão atual do schema JSONB."""
        return self._schema.schema_version

    @property
    def pipeline(self) -> PipelineConfig:
        """Configuração do pipeline."""
        return self._schema.pipeline

    @property
    def strategy(self) -> BusinessStrategyConfig:
        """Configuração de estratégia e extração de dados."""
        return self._schema.strategy

    @property
    def ai(self) -> AIConfig:
        """Configuração de IA."""
        return self._schema.ai

    @property
    def session(self) -> SessionConfig:
        """Configuração de sessão."""
        return self._schema.session

    def get_active_steps(self) -> list[str]:
        """Retorna a lista ordenada de steps ativos para o tenant.

        Filtra os steps definidos em pipeline.steps para incluir
        apenas aqueles com active_modules[step] == True.

        Returns:
            Lista de nomes de steps ativos, na ordem do pipeline.
        """
        active_modules = self._schema.pipeline.active_modules
        return [
            step
            for step in self._schema.pipeline.steps
            if active_modules.get(step, False)
        ]

    def get_ai_config(self) -> AIConfig:
        """Retorna a configuração de IA do tenant."""
        return self._schema.ai

    def get_session_ttl_seconds(self) -> int:
        """Retorna o TTL da sessão em segundos."""
        return self._schema.session.ttl_minutes * 60

    def is_channel_enabled(self, channel: str) -> bool:
        """Verifica se um canal está habilitado para o tenant.

        Args:
            channel: Nome do canal (whatsapp, kommo, etc.)

        Returns:
            True se o canal está habilitado.
        """
        channels_dict = self._schema.channels.model_dump()
        channel_config = channels_dict.get(channel, {})
        return channel_config.get("enabled", False)

    def to_dict(self) -> dict:
        """Serializa a configuração para dict."""
        return self._schema.model_dump()

    def __repr__(self) -> str:
        active = self.get_active_steps()
        return (
            f"<TenantConfig(version={self.schema_version}, "
            f"provider='{self.ai.provider}', "
            f"active_steps={active})>"
        )
