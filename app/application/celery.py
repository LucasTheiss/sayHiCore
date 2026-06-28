"""
Celery Application — Configuração completa do Celery.

Camada: application
Propósito: Instanciar e configurar o objeto Celery:
           broker URL, backend, serializer JSON, filas,
           políticas de retry e Dead Letter Queue.
Dependências externas: celery, redis
Regra arquitetural: Único lugar onde a configuração do Celery existe.
                    Serializer é JSON, NUNCA pickle (risco de segurança).

Execução:
    celery -A app.application.celery:celery_app worker --loglevel=info
"""
import os

from celery import Celery
from dotenv import load_dotenv

load_dotenv()

# ── Configurar Celery ───────────────────────────────────────────
celery_app = Celery(
    "sayhi",
    broker=os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0"),
    backend=os.getenv("CELERY_RESULT_BACKEND", "redis://localhost:6379/1"),
)

celery_app.conf.update(
    # ── Serialização ────────────────────────────────────────────
    # NUNCA pickle. JSON é seguro e interoperável.
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",

    # ── Timezone ────────────────────────────────────────────────
    timezone="UTC",
    enable_utc=True,

    # ── Retry ───────────────────────────────────────────────────
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,

    # ── Filas ───────────────────────────────────────────────────
    task_default_queue="default",
    task_queues={
        "default": {
            "exchange": "default",
            "routing_key": "default",
        },
        "dlq": {
            "exchange": "dlq",
            "routing_key": "dlq",
        },
    },

    # ── Results ─────────────────────────────────────────────────
    result_expires=3600,  # 1 hora

    # ── Worker ──────────────────────────────────────────────────
    worker_max_tasks_per_child=1000,  # Restart worker após 1000 tasks (memory leaks)
    worker_max_memory_per_child=200_000,  # 200MB max por worker

    # ── Logging ─────────────────────────────────────────────────
    worker_hijack_root_logger=False,  # Não sobrescrever structlog
)

# ── Auto-discover tasks ────────────────────────────────────────
celery_app.autodiscover_tasks(["app.application.tasks"])
