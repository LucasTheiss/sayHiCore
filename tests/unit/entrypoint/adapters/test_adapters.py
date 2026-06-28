"""
Testes unitários — Adapters de webhook.

Testa EvolutionAdapter e KommoAdapter com fixtures de payloads reais
capturados da Evolution API e Kommo CRM.

Assert: NormalizedMessage resultante com campos corretos.
"""
import uuid

import pytest

from app.entrypoint.webhooks.adapters.evolution import EvolutionAdapter
from app.entrypoint.webhooks.adapters.kommo import KommoAdapter
from app.entrypoint.webhooks.schemas import ChannelEnum, ContentTypeEnum


class TestEvolutionAdapter:
    """Testes para EvolutionAdapter."""

    def setup_method(self) -> None:
        self.adapter = EvolutionAdapter()
        self.tenant_id = uuid.UUID("550e8400-e29b-41d4-a716-446655440000")
        self.correlation_id = uuid.UUID("a1b2c3d4-e5f6-7890-abcd-ef1234567890")

    def test_extract_source_key(self, evolution_text_payload: dict) -> None:
        """Deve extrair instanceName como source_key."""
        key = self.adapter.extract_source_key(evolution_text_payload)
        assert key == "iatemarinesdr"

    def test_extract_source_key_missing(self) -> None:
        """Deve levantar ValueError se instance não existe."""
        with pytest.raises(ValueError, match="instance"):
            self.adapter.extract_source_key({"event": "messages.upsert"})

    def test_is_relevant_event_text(self, evolution_text_payload: dict) -> None:
        """messages.upsert com fromMe=False deve ser relevante."""
        assert self.adapter.is_relevant_event(evolution_text_payload) is True

    def test_is_relevant_event_from_me(
        self, evolution_from_me_payload: dict
    ) -> None:
        """messages.upsert com fromMe=True deve ser filtrado."""
        assert self.adapter.is_relevant_event(evolution_from_me_payload) is False

    def test_is_relevant_event_status(
        self, evolution_status_payload: dict
    ) -> None:
        """messages.update deve ser filtrado."""
        assert self.adapter.is_relevant_event(evolution_status_payload) is False

    def test_normalize_text_message(
        self, evolution_text_payload: dict
    ) -> None:
        """Deve normalizar mensagem de texto corretamente."""
        msg = self.adapter.normalize(
            evolution_text_payload,
            self.tenant_id,
            self.correlation_id,
        )

        assert msg.message_id == "AC58ED576C82AC8B1F42829FFADBA700"
        assert msg.tenant_id == self.tenant_id
        assert msg.channel == ChannelEnum.WHATSAPP
        assert msg.sender_id == "554198875687"
        assert msg.sender_name == "Dimingos"
        assert msg.content_type == ContentTypeEnum.TEXT
        assert msg.content == "Não. Ainda não."
        assert msg.correlation_id == self.correlation_id
        assert msg.raw_payload == evolution_text_payload


class TestKommoAdapter:
    """Testes para KommoAdapter."""

    def setup_method(self) -> None:
        self.adapter = KommoAdapter()
        self.tenant_id = uuid.UUID("550e8400-e29b-41d4-a716-446655440000")
        self.correlation_id = uuid.UUID("a1b2c3d4-e5f6-7890-abcd-ef1234567890")

    def test_extract_source_key(self, kommo_text_payload: dict) -> None:
        """Deve extrair account[id] como source_key."""
        key = self.adapter.extract_source_key(kommo_text_payload)
        assert key == "36204735"

    def test_extract_source_key_missing(self) -> None:
        """Deve levantar ValueError se account[id] não existe."""
        with pytest.raises(ValueError, match="account"):
            self.adapter.extract_source_key({"some_field": "value"})

    def test_is_relevant_event_incoming(
        self, kommo_text_payload: dict
    ) -> None:
        """Mensagem incoming deve ser relevante."""
        assert self.adapter.is_relevant_event(kommo_text_payload) is True

    def test_is_relevant_event_outgoing(
        self, kommo_outgoing_payload: dict
    ) -> None:
        """Mensagem outgoing deve ser filtrada."""
        assert self.adapter.is_relevant_event(kommo_outgoing_payload) is False

    def test_normalize_text_message(
        self, kommo_text_payload: dict
    ) -> None:
        """Deve normalizar mensagem Kommo corretamente."""
        msg = self.adapter.normalize(
            kommo_text_payload,
            self.tenant_id,
            self.correlation_id,
        )

        assert msg.message_id == "4f75309e-59b7-4b36-9a4d-1aa732c30f1a"
        assert msg.tenant_id == self.tenant_id
        assert msg.channel == ChannelEnum.KOMMO
        assert msg.sender_id == "543c7f93-e655-444e-987c-39804956b048"
        assert msg.sender_name == "Laís"
        assert msg.content_type == ContentTypeEnum.TEXT
        assert msg.content == "me passe opção do curso presencial"
        assert msg.correlation_id == self.correlation_id
