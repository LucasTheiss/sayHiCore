import uuid
import pytest
from sqlalchemy import select

from app.infrastructure.storage.router import StorageRouter
from app.infrastructure.models.tenant import Tenant
from app.infrastructure.models.message_queue import MessageQueue


@pytest.mark.asyncio
async def test_storage_router_dual_db_flow() -> None:
    """Verifica se o StorageRouter se conecta e opera nos dois bancos corretos."""
    router = StorageRouter()
    await router.initialize()

    tenant_id = uuid.uuid4()
    correlation_id = uuid.uuid4()

    try:
        # 1. Testar conexão com banco Principal
        async with router.get_primary_session() as primary_session:
            tenant = Tenant(
                id=tenant_id,
                name="Integration Test Tenant",
                config={"schema_version": 1},
            )
            primary_session.add(tenant)
            await primary_session.commit()

        # 2. Verificar persistência no banco Principal
        async with router.get_primary_session() as primary_session:
            result = await primary_session.execute(
                select(Tenant).where(Tenant.id == tenant_id)
            )
            db_tenant = result.scalar_one_or_none()
            assert db_tenant is not None
            assert db_tenant.name == "Integration Test Tenant"

        # 3. Testar conexão com banco Operacional
        async with router.get_operational_session() as operational_session:
            queue_record = MessageQueue(
                correlation_id=correlation_id,
                tenant_id=tenant_id,
                provider="evolution",
                message_id="msg_test_123",
                raw_payload={"test": "payload"},
                status="pending",
            )
            operational_session.add(queue_record)
            await operational_session.commit()

        # 4. Verificar persistência no banco Operacional
        async with router.get_operational_session() as operational_session:
            result = await operational_session.execute(
                select(MessageQueue).where(MessageQueue.correlation_id == correlation_id)
            )
            db_record = result.scalar_one_or_none()
            assert db_record is not None
            assert db_record.message_id == "msg_test_123"
            assert db_record.status == "pending"

    finally:
        # Limpar dados criados
        async with router.get_primary_session() as primary_session:
            result = await primary_session.execute(
                select(Tenant).where(Tenant.id == tenant_id)
            )
            db_tenant = result.scalar_one_or_none()
            if db_tenant:
                await primary_session.delete(db_tenant)
                await primary_session.commit()

        async with router.get_operational_session() as operational_session:
            result = await operational_session.execute(
                select(MessageQueue).where(MessageQueue.correlation_id == correlation_id)
            )
            db_record = result.scalar_one_or_none()
            if db_record:
                await operational_session.delete(db_record)
                await operational_session.commit()

        await router.close()
