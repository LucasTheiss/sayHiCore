"""
MongoDB Client — Logs estruturados, eventos e métricas.

Camada: infrastructure
Propósito: Cliente MongoDB Atlas para gravar logs estruturados,
           eventos de sistema, métricas de uso e dados de analytics.
Dependências externas: motor (MongoDB async driver)
Regra arquitetural: O StorageRouter.get_logs() retorna este cliente.
                    Quando MongoDB não está configurado, logs vão
                    para stdout via structlog.

TODO: Implementar quando MongoDB Atlas for configurado.
      Por enquanto, este módulo fornece a estrutura preparada.
"""
import os
from datetime import datetime, timezone

import structlog

logger = structlog.get_logger(__name__)


class MongoLogClient:
    """Cliente MongoDB para logs e analytics.

    Coleções planejadas:
    - webhook_events: logs de webhooks recebidos
    - pipeline_executions: logs de execução de pipeline
    - ai_interactions: logs de interações com LLM
    - errors: logs de erros e exceções

    TODO: Implementar quando MongoDB Atlas for provisionado.
    """

    def __init__(self) -> None:
        self._client = None
        self._db = None

    async def connect(self) -> None:
        """Conecta ao MongoDB Atlas."""
        mongodb_url = os.getenv("MONGODB_URL", "")
        if not mongodb_url:
            logger.info(
                "mongodb_not_configured",
                message="MONGODB_URL não configurada. Logs via stdout.",
            )
            return

        try:
            from motor.motor_asyncio import AsyncIOMotorClient

            self._client = AsyncIOMotorClient(mongodb_url)
            self._db = self._client.sayhi_logs
            logger.info("mongodb_connected")
        except Exception as e:
            logger.error("mongodb_connection_failed", error=str(e))

    async def close(self) -> None:
        """Fecha a conexão MongoDB."""
        if self._client is not None:
            self._client.close()
            self._client = None
            self._db = None

    async def log_event(
        self,
        collection: str,
        event: dict,
    ) -> None:
        """Grava um evento de log no MongoDB.

        Se MongoDB não está configurado, log vai para stdout.
        """
        event["logged_at"] = datetime.now(timezone.utc).isoformat()

        if self._db is not None:
            try:
                await self._db[collection].insert_one(event)
            except Exception as e:
                logger.error(
                    "mongodb_insert_failed",
                    collection=collection,
                    error=str(e),
                )
        else:
            # Fallback: log via structlog
            logger.info("event_logged", collection=collection, **event)


# Singleton global
mongo_client = MongoLogClient()
