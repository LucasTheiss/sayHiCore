"""
Testes unitários — TenantConfig e schemas de configuração.

Testa validação do JSONB, defaults, campos ausentes,
schema_version e módulos desabilitados.
"""
import pytest
from pydantic import ValidationError

from app.domain.tenant.config import TenantConfig
from app.domain.tenant.schemas import TenantConfigSchema


class TestTenantConfigSchema:
    """Testes para TenantConfigSchema (Pydantic)."""

    def test_minimal_config(self, minimal_tenant_config: dict) -> None:
        """Config mínima deve aplicar todos os defaults."""
        schema = TenantConfigSchema.model_validate(minimal_tenant_config)
        assert schema.schema_version == 1
        assert schema.pipeline.steps == ["welcome", "ai_chat", "human_handoff"]
        assert schema.ai.provider == "openai"
        assert schema.session.ttl_minutes == 30

    def test_full_config(self, full_tenant_config: dict) -> None:
        """Config completa deve preservar todos os valores."""
        schema = TenantConfigSchema.model_validate(full_tenant_config)
        assert schema.schema_version == 2
        assert schema.ai.provider == "openai"
        assert schema.ai.model == "gpt-4o"
        assert schema.ai.fallback_provider == "anthropic"
        assert schema.session.max_history_turns == 20

    def test_empty_config(self) -> None:
        """Config vazia deve usar todos os defaults."""
        schema = TenantConfigSchema.model_validate({})
        assert schema.schema_version == 1
        assert schema.pipeline.steps == ["welcome", "ai_chat", "human_handoff"]

    def test_invalid_temperature(self) -> None:
        """Temperatura fora do range deve falhar."""
        with pytest.raises(ValidationError):
            TenantConfigSchema.model_validate({
                "ai": {"temperature": 5.0}
            })

    def test_invalid_max_tokens(self) -> None:
        """max_tokens fora do range deve falhar."""
        with pytest.raises(ValidationError):
            TenantConfigSchema.model_validate({
                "ai": {"max_tokens": 0}
            })


class TestTenantConfig:
    """Testes para TenantConfig (wrapper de domínio)."""

    def test_from_jsonb(self, full_tenant_config: dict) -> None:
        """Deve criar TenantConfig a partir de JSONB."""
        config = TenantConfig.from_jsonb(full_tenant_config)
        assert config.schema_version == 2
        assert config.ai.provider == "openai"

    def test_get_active_steps_all(self, full_tenant_config: dict) -> None:
        """Com todos ativos, deve retornar todos os steps na ordem."""
        config = TenantConfig.from_jsonb(full_tenant_config)
        steps = config.get_active_steps()
        assert steps == ["welcome", "ai_chat", "human_handoff"]

    def test_get_active_steps_ai_disabled(
        self, ai_disabled_config: dict
    ) -> None:
        """Com AI desabilitada, não deve incluir ai_chat."""
        config = TenantConfig.from_jsonb(ai_disabled_config)
        steps = config.get_active_steps()
        assert "ai_chat" not in steps
        assert "welcome" in steps
        assert "human_handoff" in steps

    def test_get_session_ttl_seconds(
        self, full_tenant_config: dict
    ) -> None:
        """Deve converter TTL de minutos para segundos."""
        config = TenantConfig.from_jsonb(full_tenant_config)
        assert config.get_session_ttl_seconds() == 1800  # 30 * 60

    def test_is_channel_enabled(self, full_tenant_config: dict) -> None:
        """Deve verificar canais habilitados corretamente."""
        config = TenantConfig.from_jsonb(full_tenant_config)
        assert config.is_channel_enabled("whatsapp") is True
        assert config.is_channel_enabled("kommo") is False
        assert config.is_channel_enabled("telegram") is False

    def test_invalid_jsonb_raises(self) -> None:
        """JSONB inválido deve levantar ValidationError."""
        with pytest.raises(ValidationError):
            TenantConfig.from_jsonb({"ai": {"temperature": 100}})
