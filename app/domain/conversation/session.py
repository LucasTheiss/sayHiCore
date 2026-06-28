"""
SessionManager — Lógica de gestão de sessão conversacional.

Camada: domain
Propósito: Criação, recuperação e encerramento de sessões.
           Define quando uma sessão expira e como o histórico é gerenciado.
Dependências externas: (nenhuma — stdlib Python puro)
Regra arquitetural: Sem imports de FastAPI, Celery, SQLAlchemy ou Redis.
                    A interface com o cache é via injeção de dependência
                    (callbacks passados pelo caller na camada application).

Exemplo de uso:
    manager = SessionManager()
    session_id = manager.generate_session_id(tenant_id, sender_id, channel)
    context = manager.create_session_context(session_id, tenant_id, sender_id, channel)
"""
import hashlib
import uuid
from datetime import datetime, timezone

from app.domain.conversation.schemas import SessionContext


class SessionManager:
    """Gerenciador de sessões conversacionais.

    Responsabilidades:
    - Gerar session_id determinístico: hash(tenant_id + sender_id + channel)
    - Criar contextos de sessão novos
    - Atualizar sessões existentes com novas mensagens
    - Gerenciar truncamento de histórico

    Regra: O Redis é apenas cache de contexto ativo.
           O sistema de verdade é o PostgreSQL.
    """

    @staticmethod
    def generate_session_id(
        tenant_id: uuid.UUID,
        sender_id: str,
        channel: str,
    ) -> str:
        """Gera session_id determinístico.

        session_id = SHA256(tenant_id + sender_id + channel)

        O mesmo tenant + sender + channel SEMPRE produz o mesmo
        session_id, permitindo recuperar a sessão do Redis.

        Args:
            tenant_id: UUID do tenant.
            sender_id: Identificador do remetente (telefone, contact_id).
            channel: Canal de comunicação (whatsapp, kommo, etc.).

        Returns:
            Hash hexadecimal de 64 caracteres.
        """
        raw = f"{tenant_id}:{sender_id}:{channel}"
        return hashlib.sha256(raw.encode()).hexdigest()

    @staticmethod
    def create_session_context(
        session_id: str,
        tenant_id: uuid.UUID,
        sender_id: str,
        channel: str,
        summary: str | None = None,
    ) -> SessionContext:
        """Cria um novo contexto de sessão.

        Args:
            session_id: Hash gerado por generate_session_id.
            tenant_id: UUID do tenant.
            sender_id: Identificador do remetente.
            channel: Canal de comunicação.
            summary: Resumo da sessão anterior (se disponível).

        Returns:
            SessionContext novo, pronto para uso.
        """
        return SessionContext(
            session_id=session_id,
            tenant_id=tenant_id,
            sender_id=sender_id,
            channel=channel,
            is_new_session=True,
            summary=summary,
            created_at=datetime.now(timezone.utc),
        )

    @staticmethod
    def update_session_with_message(
        context: SessionContext,
        role: str,
        content: str,
        message_type: str = "text",
        max_history_turns: int = 20,
    ) -> SessionContext:
        """Adiciona mensagem ao contexto e trunca se necessário.

        Args:
            context: Sessão existente.
            role: "user" ou "assistant".
            content: Conteúdo da mensagem.
            message_type: Tipo da mensagem.
            max_history_turns: Máximo de mensagens no histórico.
                               Configurável por tenant (session.max_history_turns).

        Returns:
            SessionContext atualizado.
        """
        context.add_message(
            role=role,
            content=content,
            message_type=message_type,
            timestamp=datetime.now(timezone.utc),
        )

        # Truncar se ultrapassou o limite
        if len(context.messages) > max_history_turns:
            context.messages = context.messages[-max_history_turns:]

        # Não é mais sessão nova após a primeira mensagem
        context.is_new_session = False

        return context
