"""
Webhook Router — Endpoints de recepção de webhooks.

Camada: entrypoint
Propósito: Definir os endpoints HTTP para recepção de webhooks.
           Implementa o fluxo imutável do gateway:
           1. Identificar provedor pela rota
           2. Extrair source_key do payload
           3. Resolver tenant_id (Redis cache → banco)
           4. Validar payload
           5. Checar deduplicação (Redis TTL 24h)
           6. Gravar registro bruto com status=pending
           7. Enfileirar tarefa
           8. Retornar 200 OK
Dependências externas: fastapi
Regra arquitetural: 200 OK IMEDIATO. Sem processamento de negócio.
                    Sem tenant_id resolvido = mensagem descartada.
"""
import uuid

import structlog
from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.entrypoint.dependencies import (
    get_primary_db,
    get_operational_db,
    get_redis,
)
from app.entrypoint.webhooks.adapters.registry import adapter_registry
from app.infrastructure.cache.redis import RedisClient
from app.infrastructure.models.tenant import WebhookSource
from app.infrastructure.models.message_queue import MessageQueue

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


async def _resolve_tenant_id(
    source_key: str,
    redis: RedisClient,
    primary_db: AsyncSession,
) -> uuid.UUID | None:
    """Resolve tenant_id via cache Redis ou fallback para banco.

    Fluxo:
    1. Busca no Redis (TTL 5 min)
    2. Cache miss → busca na tabela webhook_sources
    3. Resultado armazenado no cache
    4. Retorna None se source_key não existe

    Args:
        source_key: Identificador da instância do provedor.
        redis: Cliente Redis.
        primary_db: Sessão do banco principal.

    Returns:
        UUID do tenant ou None.
    """
    # 1. Tentar cache Redis
    cached = await redis.resolve_webhook_source(source_key)
    if cached:
        return uuid.UUID(cached)

    # 2. Cache miss — buscar no banco
    result = await primary_db.execute(
        select(WebhookSource).where(
            WebhookSource.source_key == source_key,
            WebhookSource.is_active == True,  # noqa: E712
        )
    )
    webhook_source = result.scalar_one_or_none()

    if webhook_source is None:
        return None

    # 3. Cachear resultado
    await redis.cache_webhook_source(source_key, webhook_source.tenant_id)

    return webhook_source.tenant_id


@router.post("/{provider}")
async def receive_webhook(
    provider: str,
    request: Request,
    primary_db: AsyncSession = Depends(get_primary_db),
    operational_db: AsyncSession = Depends(get_operational_db),
    redis: RedisClient = Depends(get_redis),
) -> Response:
    """Endpoint principal de recepção de webhooks.

    Rota: POST /webhooks/{provider}
    Provedores suportados: evolution, kommo

    O fluxo segue a sequência imutável documentada em ARCHITECTURE.md seção 4.
    Retorna 200 OK ANTES de qualquer processamento.

    Args:
        provider: Nome do provedor (path parameter).
        request: Request FastAPI com o payload.
        primary_db: Sessão do banco principal (DI).
        operational_db: Sessão do banco operacional (DI).
        redis: Cliente Redis (DI).
    """
    # Gerar correlation_id para toda a cadeia
    correlation_id = uuid.uuid4()
    log = logger.bind(correlation_id=str(correlation_id), provider=provider)

    # ── 1. Obter payload bruto ──────────────────────────────────
    content_type = request.headers.get("content-type", "")

    if "application/x-www-form-urlencoded" in content_type:
        # Kommo envia form-encoded
        form_data = await request.form()
        raw_payload = dict(form_data)
    else:
        # Evolution e outros enviam JSON
        try:
            raw_payload = await request.json()
        except Exception:
            log.warning("webhook_invalid_payload", error="JSON decode failed")
            return Response(status_code=200, content="OK")

    # ── 2. Obter adapter pelo provedor ──────────────────────────
    try:
        adapter = adapter_registry.get_adapter(provider)
    except ValueError as e:
        log.warning("webhook_unknown_provider", error=str(e))
        return Response(status_code=200, content="OK")

    # ── 3. Verificar se é evento relevante ──────────────────────
    if not adapter.is_relevant_event(raw_payload):
        log.debug("webhook_irrelevant_event")
        return Response(status_code=200, content="OK")

    # ── 4. Extrair source_key ───────────────────────────────────
    try:
        source_key = adapter.extract_source_key(raw_payload)
    except ValueError as e:
        log.warning("webhook_no_source_key", error=str(e))
        return Response(status_code=200, content="OK")

    log = log.bind(source_key=source_key)

    # ── 5. Resolver tenant_id ───────────────────────────────────
    tenant_id = await _resolve_tenant_id(source_key, redis, primary_db)

    if tenant_id is None:
        log.error(
            "webhook_tenant_not_found",
            message="source_key não mapeado para nenhum tenant",
        )
        return Response(status_code=200, content="OK")

    log = log.bind(tenant_id=str(tenant_id))

    # ── 6. Normalizar payload ───────────────────────────────────
    try:
        normalized = adapter.normalize(raw_payload, tenant_id, correlation_id)
    except (ValueError, Exception) as e:
        log.error("webhook_normalization_failed", error=str(e))
        return Response(status_code=200, content="OK")

    # ── 7. Checar deduplicação ──────────────────────────────────
    is_duplicate = await redis.check_deduplication(normalized.message_id)
    if is_duplicate:
        log.info(
            "webhook_deduplicated",
            message_id=normalized.message_id,
        )
        # Salvar registro como deduplicated
        dedup_record = MessageQueue(
            correlation_id=correlation_id,
            tenant_id=tenant_id,
            provider=provider,
            message_id=normalized.message_id,
            raw_payload=raw_payload,
            normalized_payload=normalized.model_dump(mode="json"),
            status="deduplicated",
        )
        operational_db.add(dedup_record)
        await operational_db.commit()
        return Response(status_code=200, content="OK")

    # ── 8. Gravar registro bruto (status: pending) ──────────────
    queue_record = MessageQueue(
        correlation_id=correlation_id,
        tenant_id=tenant_id,
        provider=provider,
        message_id=normalized.message_id,
        raw_payload=raw_payload,
        normalized_payload=normalized.model_dump(mode="json"),
        status="pending",
    )
    operational_db.add(queue_record)
    await operational_db.commit()

    # ── 9. Enfileirar tarefa no Celery ──────────────────────────
    try:
        from app.application.tasks.process_message import process_message

        process_message.delay(
            normalized.model_dump(mode="json"),
            str(queue_record.id),
        )
        log.info(
            "webhook_enqueued",
            message_id=normalized.message_id,
            queue_id=str(queue_record.id),
        )
    except Exception as e:
        log.error("webhook_enqueue_failed", error=str(e))
        # Mensagem persiste no banco com status pending
        # O worker pode ser configurado para re-scanear pendentes

    # ── 10. Retornar 200 OK imediatamente ───────────────────────
    return Response(status_code=200, content="OK")
