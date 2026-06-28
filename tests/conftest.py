"""
Test fixtures globais compartilhadas.

Propósito: Fixtures para testes unitários e de integração:
           - Factories de objetos de domínio
           - Fixtures de JSONB de configuração
           - Fixtures de payloads de webhook

Nota: Testes unitários NÃO usam banco ou fila — apenas mocks.
      Testes de integração usam banco e Redis de teste reais.
"""
import uuid
from datetime import datetime, timezone

import pytest
from dotenv import load_dotenv

load_dotenv()



# ─── Fixtures de Tenant Config ──────────────────────────────────

@pytest.fixture
def minimal_tenant_config() -> dict:
    """Configuração mínima de tenant (defaults aplicados pelo Pydantic)."""
    return {"schema_version": 1}


@pytest.fixture
def full_tenant_config() -> dict:
    """Configuração completa de tenant com todos os campos."""
    return {
        "schema_version": 2,
        "pipeline": {
            "steps": ["welcome", "ai_chat", "human_handoff"],
            "active_modules": {
                "welcome": True,
                "ai_chat": True,
                "human_handoff": True,
            },
        },
        "ai": {
            "provider": "openai",
            "model": "gpt-4o",
            "fallback_provider": "anthropic",
            "fallback_model": "claude-sonnet-4-6",
            "system_prompt": "Você é um assistente de atendimento.",
            "max_tokens": 1024,
            "temperature": 0.7,
        },
        "session": {
            "ttl_minutes": 30,
            "max_history_turns": 20,
            "save_summary_on_expiry": False,
        },
        "channels": {
            "whatsapp": {"enabled": True},
            "kommo": {"enabled": False},
        },
    }


@pytest.fixture
def ai_disabled_config() -> dict:
    """Configuração com AI desabilitada."""
    return {
        "schema_version": 1,
        "pipeline": {
            "steps": ["welcome", "human_handoff"],
            "active_modules": {
                "welcome": True,
                "ai_chat": False,
                "human_handoff": True,
            },
        },
    }


# ─── Fixtures de Payloads de Webhook ────────────────────────────

@pytest.fixture
def evolution_text_payload() -> dict:
    """Payload real da Evolution API — mensagem de texto."""
    return {
        "event": "messages.upsert",
        "instance": "iatemarinesdr",
        "data": {
            "key": {
                "remoteJid": "554198875687@s.whatsapp.net",
                "fromMe": False,
                "id": "AC58ED576C82AC8B1F42829FFADBA700",
            },
            "pushName": "Dimingos",
            "message": {
                "conversation": "Não. Ainda não.",
            },
            "messageType": "conversation",
            "messageTimestamp": 1782265409,
        },
    }


@pytest.fixture
def evolution_from_me_payload() -> dict:
    """Payload da Evolution API — mensagem enviada pelo bot (fromMe=True)."""
    return {
        "event": "messages.upsert",
        "instance": "iatemarinesdr",
        "data": {
            "key": {
                "remoteJid": "554198875687@s.whatsapp.net",
                "fromMe": True,
                "id": "SENT_MESSAGE_ID",
            },
            "pushName": "Bot",
            "message": {"conversation": "Resposta do bot"},
            "messageType": "conversation",
            "messageTimestamp": 1782265410,
        },
    }


@pytest.fixture
def evolution_status_payload() -> dict:
    """Payload da Evolution API — evento de status (não é mensagem)."""
    return {
        "event": "messages.update",
        "instance": "iatemarinesdr",
        "data": {"status": "READ"},
    }


@pytest.fixture
def kommo_text_payload() -> dict:
    """Payload real do Kommo CRM — mensagem de texto incoming."""
    return {
        "account[subdomain]": "movemedical",
        "account[id]": "36204735",
        "message[add][0][id]": "4f75309e-59b7-4b36-9a4d-1aa732c30f1a",
        "message[add][0][chat_id]": "d3480531-e895-4da0-94fc-2e5c72f63244",
        "message[add][0][talk_id]": "108",
        "message[add][0][contact_id]": "46730370",
        "message[add][0][text]": "me passe opção do curso presencial",
        "message[add][0][created_at]": "1782219774",
        "message[add][0][message_type]": "text",
        "message[add][0][type]": "incoming",
        "message[add][0][author][id]": "543c7f93-e655-444e-987c-39804956b048",
        "message[add][0][author][type]": "external",
        "message[add][0][author][name]": "Laís",
        "message[add][0][origin]": "waba",
    }


@pytest.fixture
def kommo_outgoing_payload() -> dict:
    """Payload do Kommo — mensagem outgoing (do operador, não do lead)."""
    return {
        "account[id]": "36204735",
        "message[add][0][id]": "outgoing-msg-id",
        "message[add][0][text]": "Resposta do operador",
        "message[add][0][type]": "outgoing",
        "message[add][0][message_type]": "text",
    }


# ─── Fixtures de IDs ────────────────────────────────────────────

@pytest.fixture
def sample_tenant_id() -> uuid.UUID:
    """UUID de tenant para testes."""
    return uuid.UUID("550e8400-e29b-41d4-a716-446655440000")


@pytest.fixture
def sample_correlation_id() -> uuid.UUID:
    """UUID de correlation_id para testes."""
    return uuid.UUID("a1b2c3d4-e5f6-7890-abcd-ef1234567890")
