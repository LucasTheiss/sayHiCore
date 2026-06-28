"""
Testes unitários — Pipeline Steps e PipelineFactory.

Testa cada Step isolado com mocks, e a montagem da chain
pela PipelineFactory.
"""
import uuid

import pytest

from app.domain.conversation.schemas import SessionContext
from app.domain.pipeline.base_step import PipelineContext
from app.domain.pipeline.factory import PipelineFactory
from app.domain.pipeline.steps.welcome import WelcomeStep
from app.domain.pipeline.steps.ai_chat import AIChatStep
from app.domain.pipeline.steps.human_handoff import HumanHandoffStep
from app.domain.tenant.config import TenantConfig


def _make_context(
    user_message: str = "Olá",
    is_new_session: bool = True,
    tenant_config_dict: dict | None = None,
    **kwargs,  # type: ignore[no-untyped-def]
) -> PipelineContext:
    """Helper para criar PipelineContext de teste."""
    tenant_id = uuid.UUID("550e8400-e29b-41d4-a716-446655440000")
    correlation_id = uuid.UUID("a1b2c3d4-e5f6-7890-abcd-ef1234567890")

    config_dict = tenant_config_dict or {
        "schema_version": 1,
        "pipeline": {
            "steps": ["welcome", "ai_chat", "human_handoff"],
            "active_modules": {
                "welcome": True,
                "ai_chat": True,
                "human_handoff": True,
            },
        },
    }
    tenant_config = TenantConfig.from_jsonb(config_dict)

    session = SessionContext(
        session_id="test-session-id",
        tenant_id=tenant_id,
        sender_id="554199999999",
        channel="whatsapp",
        is_new_session=is_new_session,
    )

    return PipelineContext(
        tenant_id=tenant_id,
        correlation_id=correlation_id,
        message_id="MSG123",
        sender_id="554199999999",
        channel="whatsapp",
        user_message=user_message,
        tenant_config=tenant_config,
        session=session,
        **kwargs,
    )


class TestWelcomeStep:
    """Testes para WelcomeStep."""

    @pytest.mark.asyncio
    async def test_new_session_triggers_welcome(self) -> None:
        """Sessão nova deve marcar welcome_triggered=True."""
        step = WelcomeStep()
        context = _make_context(is_new_session=True)

        result = await step.execute(context)

        assert result.metadata["welcome_triggered"] is True
        assert result.metadata["is_first_contact"] is True

    @pytest.mark.asyncio
    async def test_existing_session_no_welcome(self) -> None:
        """Sessão existente não deve triggerar welcome."""
        step = WelcomeStep()
        context = _make_context(is_new_session=False)

        result = await step.execute(context)

        assert result.metadata["welcome_triggered"] is False

    @pytest.mark.asyncio
    async def test_no_ai_provides_default_response(self) -> None:
        """Sem ai_chat ativo, deve fornecer resposta padrão."""
        step = WelcomeStep()
        context = _make_context(
            is_new_session=True,
            tenant_config_dict={
                "pipeline": {
                    "steps": ["welcome", "human_handoff"],
                    "active_modules": {
                        "welcome": True,
                        "ai_chat": False,
                        "human_handoff": True,
                    },
                },
            },
        )

        result = await step.execute(context)
        assert result.response is not None
        assert "atendente" in result.response.lower()


class TestHumanHandoffStep:
    """Testes para HumanHandoffStep."""

    @pytest.mark.asyncio
    async def test_keyword_triggers_handoff(self) -> None:
        """Mensagem com keyword de handoff deve triggerar transbordo."""
        step = HumanHandoffStep()
        context = _make_context(user_message="quero falar com um atendente")

        result = await step.execute(context)

        assert result.metadata["handoff_triggered"] is True
        assert result.should_continue is False
        assert result.response is not None

    @pytest.mark.asyncio
    async def test_normal_message_no_handoff(self) -> None:
        """Mensagem normal não deve triggerar handoff."""
        step = HumanHandoffStep()
        context = _make_context(user_message="Olá, bom dia!")

        result = await step.execute(context)

        assert result.metadata["handoff_triggered"] is False
        assert result.should_continue is True

    @pytest.mark.asyncio
    async def test_manual_attendance_flag(self) -> None:
        """Flag de atendimento manual deve triggerar handoff."""
        step = HumanHandoffStep()
        context = _make_context(user_message="Olá")
        context.metadata["atendimento_manual"] = True

        result = await step.execute(context)

        assert result.metadata["handoff_triggered"] is True
        assert result.should_continue is False


class TestAIChatStep:
    """Testes para AIChatStep."""

    @pytest.mark.asyncio
    async def test_no_provider_raises_error(self) -> None:
        """Sem ai_provider injetado deve levantar StepError."""
        from app.domain.pipeline.base_step import StepError

        step = AIChatStep()
        context = _make_context()
        context.ai_provider = None

        with pytest.raises(StepError, match="AIProvider"):
            await step.execute(context)


class TestPipelineFactory:
    """Testes para PipelineFactory."""

    def test_create_full_pipeline(self, full_tenant_config: dict) -> None:
        """Deve criar pipeline com todos os steps ativos."""
        config = TenantConfig.from_jsonb(full_tenant_config)
        factory = PipelineFactory()
        pipeline = factory.create_pipeline(config)

        step_names = [s.step_name for s in pipeline]
        assert step_names == ["welcome", "ai_chat", "human_handoff"]

    def test_create_pipeline_ai_disabled(
        self, ai_disabled_config: dict
    ) -> None:
        """Com AI disabled, pipeline não deve incluir ai_chat."""
        config = TenantConfig.from_jsonb(ai_disabled_config)
        factory = PipelineFactory()
        pipeline = factory.create_pipeline(config)

        step_names = [s.step_name for s in pipeline]
        assert "ai_chat" not in step_names
        assert "welcome" in step_names

    def test_create_empty_pipeline(self) -> None:
        """Sem steps ativos, pipeline deve ser vazio."""
        config = TenantConfig.from_jsonb({
            "pipeline": {
                "steps": [],
                "active_modules": {},
            },
        })
        factory = PipelineFactory()
        pipeline = factory.create_pipeline(config)

        assert len(pipeline) == 0

    @pytest.mark.asyncio
    async def test_execute_pipeline_stops_on_handoff(self) -> None:
        """Pipeline deve parar quando should_continue=False."""
        factory = PipelineFactory()
        context = _make_context(
            user_message="quero falar com atendente"
        )

        config = TenantConfig.from_jsonb({
            "pipeline": {
                "steps": ["human_handoff", "welcome"],
                "active_modules": {
                    "human_handoff": True,
                    "welcome": True,
                },
            },
        })
        pipeline = factory.create_pipeline(config)
        result = await factory.execute_pipeline(pipeline, context)

        # Handoff deve ter parado a chain
        assert result.metadata["handoff_triggered"] is True
        assert result.should_continue is False
