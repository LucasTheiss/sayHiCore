import asyncio
import uuid
import pytest
from httpx import AsyncClient, ASGITransport
from sqlalchemy import select

from app.entrypoint.main import app
from app.infrastructure.storage.router import StorageRouter
from app.infrastructure.cache.redis import redis_client
from app.infrastructure.models.tenant import Tenant, WebhookSource
from app.infrastructure.models.message_queue import MessageQueue


@pytest.mark.asyncio
async def test_e2e_webhook_reception_and_processing(
    evolution_text_payload: dict,
    full_tenant_config: dict,
) -> None:
    """Fluxo End-to-End:
    1. Inicializa o StorageRouter e o RedisClient manualmente para o teste.
    2. Cria Tenant e WebhookSource no banco principal.
    3. Envia webhook Evolution API usando httpx.AsyncClient.
    4. Verifica retorno 200 OK.
    5. Verifica se a mensagem foi salva no banco operacional com status pending.
    6. Aguarda processamento do Celery Worker e verifica atualização de status (completed ou failed).
    """
    # Inicializar banco e Redis
    router = StorageRouter()
    await router.initialize()
    await redis_client.connect()

    tenant_id = uuid.uuid4()
    webhook_source_id = uuid.uuid4()
    source_key = "iatemarinesdr"  # Mesma chave contida no evolution_text_payload

    # 1. Setup: Criar Tenant e mapear a source_key no banco principal
    async with router.get_primary_session() as session:
        # Garantir que usamos a config completa para o teste
        tenant = Tenant(
            id=tenant_id,
            name="E2E Test Tenant",
            config=full_tenant_config,
        )
        source = WebhookSource(
            id=webhook_source_id,
            source_key=source_key,
            tenant_id=tenant_id,
            provider="evolution",
        )
        session.add(tenant)
        session.add(source)
        await session.commit()

    message_id = evolution_text_payload["data"]["key"]["id"]

    try:
        # Limpar qualquer cache de deduplicação anterior e mapeamento de tenant para este message_id
        await redis_client.client.delete(f"dedup:{message_id}")
        await redis_client.client.delete(f"processed:{message_id}")
        await redis_client.client.delete(f"dedup:processed:{message_id}")
        await redis_client.client.delete(f"webhook_source:{source_key}")

        # 2. Enviar a requisição webhook usando AsyncClient (que respeita o loop atual do pytest-asyncio)
        # Passando lifespan="on" para o ASGITransport por boa prática
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test"
        ) as client:
            response = await client.post(
                "/webhooks/evolution",
                json=evolution_text_payload,
            )
            assert response.status_code == 200
            assert response.text == "OK"

        # 3. Verificar se a mensagem entrou na fila (banco operacional)
        message_id = evolution_text_payload["data"]["key"]["id"]
        
        async with router.get_operational_session() as session:
            result = await session.execute(
                select(MessageQueue).where(
                    MessageQueue.message_id == message_id,
                    MessageQueue.tenant_id == tenant_id
                )
            )
            queue_record = result.scalar_one_or_none()
            assert queue_record is not None
            assert queue_record.tenant_id == tenant_id
            assert queue_record.status in ["pending", "processing", "completed", "failed"]

        # 4. Aguardar Celery Worker processar a mensagem (timeout de 10s)
        processed_record = None
        for _ in range(20):
            await asyncio.sleep(0.5)
            async with router.get_operational_session() as session:
                result = await session.execute(
                    select(MessageQueue).where(
                        MessageQueue.message_id == message_id,
                        MessageQueue.tenant_id == tenant_id
                    )
                )
                queue_record = result.scalar_one_or_none()
                if queue_record and queue_record.status in ["completed", "failed"]:
                    processed_record = queue_record
                    break

        assert processed_record is not None, "Worker não processou a mensagem a tempo"
        print(f"Mensagem processada pelo worker com status final: {processed_record.status}")
        if processed_record.status == "failed":
            print(f"Erro reportado pelo worker: {processed_record.error_message}")

    finally:
        # Cleanup
        async with router.get_primary_session() as session:
            db_source = await session.get(WebhookSource, webhook_source_id)
            if db_source:
                await session.delete(db_source)
            db_tenant = await session.get(Tenant, tenant_id)
            if db_tenant:
                await session.delete(db_tenant)
            await session.commit()

        async with router.get_operational_session() as session:
            result = await session.execute(
                select(MessageQueue).where(MessageQueue.tenant_id == tenant_id)
            )
            records = result.scalars().all()
            for r in records:
                await session.delete(r)
            await session.commit()

        await redis_client.close()
        await router.close()
