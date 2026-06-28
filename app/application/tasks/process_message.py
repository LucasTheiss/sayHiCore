"""
process_message — Task principal do Celery.

Camada: application
Propósito: Recebe NormalizedMessage da fila, busca configuração do tenant,
           instancia PipelineFactory, executa a chain de Steps e persiste
           o resultado.
Dependências externas: celery, sqlalchemy, redis
Regra arquitetural: Orquestração de fluxo, sem lógica de negócio.
                    Toda lógica de negócio está em domain/.
                    Idempotência: verifica message_id antes de processar.

Exemplo:
    process_message.delay(normalized_message_dict, queue_record_id)
"""
import asyncio
import uuid
from datetime import datetime, timezone

import structlog

from app.application.celery import celery_app
from app.domain.conversation.schemas import SessionContext
from app.domain.conversation.session import SessionManager
from app.domain.pipeline.base_step import PipelineContext
from app.domain.pipeline.factory import PipelineFactory
from app.domain.tenant.config import TenantConfig

logger = structlog.get_logger(__name__)


def _run_async(coro):  # type: ignore[no-untyped-def]
    """Roda coroutine async em contexto sync do Celery.

    O Celery roda workers sync por padrão. Esta helper
    cria um event loop para executar código async.
    """
    try:
        loop = asyncio.get_event_loop()
        if loop.is_closed():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(coro)


@celery_app.task(
    name="process_message",
    bind=True,
    max_retries=3,
    default_retry_delay=5,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=60,
    acks_late=True,
)
def process_message(
    self,  # type: ignore[no-untyped-def]
    normalized_message: dict,
    queue_record_id: str,
) -> dict:
    """Task principal: processa uma mensagem normalizada.

    Fluxo:
    1. Extrair dados da mensagem
    2. Verificar idempotência (message_id já processado?)
    3. Buscar configuração do tenant
    4. Resolver/criar sessão conversacional
    5. Montar pipeline via PipelineFactory
    6. Executar chain de Steps
    7. Persistir resultado e atualizar status
    8. Responder ao canal (futuro)

    Args:
        normalized_message: Dict serializado do NormalizedMessage.
        queue_record_id: UUID do registro na message_queue.

    Returns:
        Dict com resultado do processamento.
    """
    return _run_async(
        _process_message_async(self, normalized_message, queue_record_id)
    )


async def _process_message_async(
    task,  # type: ignore[no-untyped-def]
    normalized_message: dict,
    queue_record_id: str,
) -> dict:
    """Implementação async do processamento de mensagem."""

    # Imports tardios para evitar import circular na inicialização
    from app.infrastructure.cache.redis import RedisClient
    from app.infrastructure.models.conversation import Chat, ChatMessage, DadosCliente
    from app.infrastructure.models.message_queue import MessageQueue
    from app.infrastructure.storage.operational import get_operational_session_factory
    from app.infrastructure.storage.primary import get_primary_session_factory
    from app.infrastructure.ai_providers.factory import AIProviderFactory
    from app.infrastructure.messaging.factory import MessagingFactory
    from app.infrastructure.models.tenant import Tenant
    from sqlalchemy import select, update

    correlation_id = normalized_message.get("correlation_id", str(uuid.uuid4()))
    tenant_id = normalized_message.get("tenant_id", "")
    message_id = normalized_message.get("message_id", "")

    log = logger.bind(
        correlation_id=correlation_id,
        tenant_id=tenant_id,
        message_id=message_id,
        queue_record_id=queue_record_id,
    )

    log.info("task_started")

    # ── 1. Conectar Redis ───────────────────────────────────────
    redis = RedisClient()
    await redis.connect()

    try:
        # ── 2. Idempotência ─────────────────────────────────────
        is_duplicate = await redis.check_deduplication(
            f"processed:{message_id}"
        )
        if is_duplicate:
            log.info("task_deduplicated", reason="message already processed")
            return {"status": "deduplicated", "message_id": message_id}

        # ── 3. Buscar configuração do tenant ────────────────────
        primary_factory = get_primary_session_factory()
        async with primary_factory() as session:
            result = await session.execute(
                select(Tenant).where(
                    Tenant.id == uuid.UUID(tenant_id),
                    Tenant.is_active == True,  # noqa: E712
                )
            )
            tenant = result.scalar_one_or_none()

            if tenant is None:
                log.error("task_tenant_not_found")
                return {"status": "failed", "error": "tenant not found"}

            tenant_config = TenantConfig.from_jsonb(tenant.config)

        log.info(
            "task_tenant_loaded",
            active_steps=tenant_config.get_active_steps(),
        )

        # ── 4. Resolver sessão conversacional ───────────────────
        sender_id = normalized_message.get("sender_id", "")
        channel = normalized_message.get("channel", "whatsapp")
        session_manager = SessionManager()

        session_id = session_manager.generate_session_id(
            uuid.UUID(tenant_id), sender_id, channel
        )

        # Buscar sessão existente no Redis
        cached_session = await redis.get_session(session_id)
        if cached_session:
            session_context = SessionContext.from_cache_dict(cached_session)
            session_context.is_new_session = False
        else:
            session_context = session_manager.create_session_context(
                session_id=session_id,
                tenant_id=uuid.UUID(tenant_id),
                sender_id=sender_id,
                channel=channel,
            )

        # ── 5. Montar pipeline ──────────────────────────────────
        factory = PipelineFactory()
        pipeline = factory.create_pipeline(tenant_config)

        try:
            ai_provider = AIProviderFactory.get_provider(tenant_config.ai.provider)
        except ValueError as e:
            log.error("task_invalid_ai_provider", error=str(e))
            return {"status": "failed", "error": f"Invalid AI provider: {tenant_config.ai.provider}"}

        # Buscar dados do cliente (Lead) para injetar no contexto da IA
        lead_data = None
        primary_factory = get_primary_session_factory()
        async with primary_factory() as session:
            dados_cli_result = await session.execute(
                select(DadosCliente).where(
                    DadosCliente.tenant_id == uuid.UUID(tenant_id),
                    DadosCliente.telefone == sender_id
                )
            )
            dados_cli = dados_cli_result.scalar_one_or_none()
            if dados_cli:
                lead_data = dados_cli.dados_negocio

        # ── 6. Criar PipelineContext ────────────────────────────
        context = PipelineContext(
            tenant_id=uuid.UUID(tenant_id),
            correlation_id=uuid.UUID(correlation_id),
            message_id=message_id,
            sender_id=sender_id,
            sender_name=normalized_message.get("sender_name"),
            channel=channel,
            content_type=normalized_message.get("content_type", "text"),
            user_message=normalized_message.get("content", ""),
            tenant_config=tenant_config,
            session=session_context,
            ai_provider=ai_provider,
            lead_data=lead_data,
        )

        # ── 7. Executar pipeline ────────────────────────────────
        log.info("pipeline_executing", steps=[s.step_name for s in pipeline])
        context = await factory.execute_pipeline(pipeline, context)

        # ── 8. Atualizar sessão no Redis ────────────────────────
        if session_context is not None:
            session_manager.update_session_with_message(
                session_context,
                role="user",
                content=normalized_message.get("content", ""),
                message_type=normalized_message.get("content_type", "text"),
                max_history_turns=tenant_config.session.max_history_turns,
            )
            if context.response:
                session_manager.update_session_with_message(
                    session_context,
                    role="assistant",
                    content=context.response,
                    max_history_turns=tenant_config.session.max_history_turns,
                )
            await redis.set_session(
                session_id,
                session_context.to_cache_dict(),
                ttl_seconds=tenant_config.get_session_ttl_seconds(),
            )

        # ── 9. Persistir resultado ──────────────────────────────
        async with primary_factory() as session:
            # Buscar ou criar chat
            chat_result = await session.execute(
                select(Chat).where(Chat.session_id == session_id)
            )
            chat = chat_result.scalar_one_or_none()

            if chat is None:
                chat = Chat(
                    tenant_id=uuid.UUID(tenant_id),
                    phone=sender_id,
                    channel=channel,
                    session_id=session_id,
                    correlation_id=uuid.UUID(correlation_id),
                )
                session.add(chat)
                await session.flush()

            # Salvar mensagem
            chat_message = ChatMessage(
                chat_id=chat.id,
                tenant_id=uuid.UUID(tenant_id),
                correlation_id=uuid.UUID(correlation_id),
                phone=sender_id,
                user_message=normalized_message.get("content", ""),
                bot_message=context.response,
                message_type=normalized_message.get("content_type", "text"),
                ai_provider=context.ai_provider_name,
                tokens_used=context.tokens_used,
                cost_usd=context.cost_usd,
                latency_ms=context.latency_ms,
            )
            session.add(chat_message)
            
            # Atualizar DadosCliente se houver dados extraídos
            extracted = context.metadata.get("extracted_data")
            if extracted:
                dados_cli_result = await session.execute(
                    select(DadosCliente).where(
                        DadosCliente.tenant_id == uuid.UUID(tenant_id),
                        DadosCliente.telefone == sender_id
                    )
                )
                dados_cli = dados_cli_result.scalar_one_or_none()
                
                if dados_cli is None:
                    dados_cli = DadosCliente(
                        tenant_id=uuid.UUID(tenant_id),
                        telefone=sender_id,
                        nomewpp=normalized_message.get("sender_name"),
                        dados_negocio={},
                    )
                    session.add(dados_cli)
                    
                dados_negocio = dados_cli.dados_negocio or {}
                etapa_atual = extracted.get("etapa_atual")
                if etapa_atual:
                    dados_negocio["etapa_atual"] = etapa_atual
                    
                    # Máquina de estados: checar side effects (Ações de Fase)
                    strategy = tenant_config.strategy
                    
                    # 1. Checar se entrou ou saiu de venda perdida
                    if etapa_atual == "venda_perdida":
                        dados_cli.venda_perdida = True
                    else:
                        # Se a IA transitou para outra etapa, o lead reviveu
                        dados_cli.venda_perdida = False
                        
                    # 2. Checar ActionConfig mapeada no JSONB
                    if etapa_atual in strategy.acoes_de_fase:
                        action = strategy.acoes_de_fase[etapa_atual]
                        if action.desativar_ia:
                            dados_cli.atendimento_ia = False
                            
                        # O notificar_canal será implementado em outra fase/módulo
                        
                if extracted.get("dados_extraidos"):
                    dados_negocio.update(extracted["dados_extraidos"])
                    
                # Forçar SQLAlchemy a reconhecer mutação do JSONB
                dados_cli.dados_negocio = dados_negocio.copy()

            await session.commit()

        # ── 9.5 Enviar resposta (Outbound Messaging) ────────────
        if context.response:
            try:
                sender = MessagingFactory.get_sender(channel, tenant_config.channels)
                await sender.send_message(recipient_id=sender_id, content=context.response)
            except Exception as e:
                log.error("outbound_message_failed", error=str(e), channel=channel)

        # ── 10. Atualizar status no banco operacional ───────────
        operational_factory = get_operational_session_factory()
        async with operational_factory() as session:
            await session.execute(
                update(MessageQueue)
                .where(MessageQueue.id == uuid.UUID(queue_record_id))
                .values(
                    status="completed",
                    processed_at=datetime.now(timezone.utc),
                )
            )
            await session.commit()

        # Marcar como processado para idempotência
        await redis.mark_processed(f"processed:{message_id}")

        log.info(
            "task_completed",
            response_length=len(context.response) if context.response else 0,
            tokens_used=context.tokens_used,
            handoff=context.metadata.get("handoff_triggered", False),
        )

        return {
            "status": "completed",
            "message_id": message_id,
            "response": context.response,
            "tokens_used": context.tokens_used,
            "cost_usd": context.cost_usd,
        }

    except Exception as e:
        log.error("task_failed", error=str(e), error_type=type(e).__name__)

        # Atualizar status para failed no banco operacional
        try:
            operational_factory = get_operational_session_factory()
            async with operational_factory() as session:
                await session.execute(
                    update(MessageQueue)
                    .where(MessageQueue.id == uuid.UUID(queue_record_id))
                    .values(
                        status="failed",
                        error_message=str(e),
                        processed_at=datetime.now(timezone.utc),
                    )
                )
                await session.commit()
        except Exception as db_err:
            log.error("task_status_update_failed", error=str(db_err))

        raise  # Re-raise para Celery retry

    finally:
        await redis.close()
