# DECISIONS.md — Registro de Decisões Técnicas

---

## 2026-06-24 — Alembic: banco único para migrations iniciais

**Contexto**: A arquitetura define dois bancos PostgreSQL (principal e operacional) em instâncias separadas. O Alembic por padrão gerencia um único banco.

**Opções consideradas**:
1. Alembic com multidb branch labels (um branch por banco)
2. Dois arquivos alembic.ini separados
3. Alembic apenas no banco principal; banco operacional com DDL manual
4. Alembic apenas no banco principal; modelo do operacional usa Base separada

**Decisão**: Opção 4 — Alembic gerencia apenas o banco principal. O modelo `MessageQueue` usa `OperationalBase` separada. DDL do banco operacional será aplicado manualmente ou com script separado.

**Razão**: Simplicidade para MVP. O banco operacional tem uma única tabela (`message_queue`) que muda raramente. Configurar multidb no Alembic adiciona complexidade sem benefício proporcional neste estágio.

**Impacto**: `app/infrastructure/models/message_queue.py` usa `OperationalBase` em vez de `Base`. Migrations do Alembic só cobrem tabelas do banco principal.

---

## 2026-06-24 — Kommo form-encoded: tratamento no webhook router

**Contexto**: O Kommo envia webhooks como `application/x-www-form-urlencoded`, não JSON. O payload chega com chaves em bracket notation: `account[id]`, `message[add][0][text]`, etc.

**Opções consideradas**:
1. Middleware para converter form-encoded em JSON nested
2. Tratar no router: detectar content-type e usar `request.form()`
3. Forçar todos os provedores a enviar JSON

**Decisão**: Opção 2 — O webhook router detecta o content-type e usa `request.form()` para Kommo, `request.json()` para outros.

**Razão**: Mais simples e direto. O Kommo não permite alterar o formato de envio. O adapter já sabe lidar com as chaves bracket notation.

**Impacto**: `app/entrypoint/webhooks/router.py` tem lógica de detecção de content-type.

---

## 2026-06-24 — dados_cliente agrupado com modelos de conversa

**Contexto**: A documentação define `models/conversation.py` como "ORM: chats, chat_messages, dados_cliente". A tabela `dados_cliente` está no banco principal junto com chats.

**Opções consideradas**:
1. `dados_cliente` em arquivo separado (`models/client.py`)
2. `dados_cliente` em `models/conversation.py` conforme docs
3. `dados_cliente` em `models/tenant.py`

**Decisão**: Opção 2 — Seguir documentação: `dados_cliente` fica em `models/conversation.py`.

**Razão**: Fidelidade à arquitetura documentada. `dados_cliente` está semanticamente ligado ao contexto de conversa (perfil do lead que participa das conversas).

**Impacto**: `app/infrastructure/models/conversation.py` contém 5 modelos: Chat, ChatMessage, DadosCliente, Document, BibliotecaResposta.

---

## 2026-06-24 — Celery sync com wrapper async

**Contexto**: Celery roda workers sync por padrão, mas a infraestrutura (SQLAlchemy, Redis) é async.

**Opções consideradas**:
1. Celery com worker async (experimental, instável)
2. Wrapper `_run_async()` que cria event loop para cada task
3. Usar versão sync de SQLAlchemy e Redis no worker

**Decisão**: Opção 2 — Wrapper `_run_async()` que roda código async dentro da task sync do Celery.

**Razão**: Permite reusar toda a infraestrutura async já implementada sem duplicar código. O overhead de criar event loop por task é aceitável (< 1ms).

**Impacto**: `app/application/tasks/process_message.py` usa `_run_async()` internamente.

---

## 2026-06-24 — structlog como logging padrão

**Contexto**: A arquitetura exige logs JSON estruturados com correlation_id em todos os componentes.

**Opções consideradas**:
1. Python logging stdlib com JSON formatter
2. structlog
3. loguru

**Decisão**: structlog — structured logging com processadores configuráveis.

**Razão**: Integra naturalmente com o padrão de correlation_id via context variables. Suporta both JSON (produção) e console colorido (desenvolvimento). Mais maduro para logging estruturado que loguru.

**Impacto**: Todos os módulos usam `structlog.get_logger()`. Configuração centralizada em `app/entrypoint/main.py`.

---

## 2026-06-24 — pgvector com import condicional

**Contexto**: As tabelas `documents` e `biblioteca_respostas` usam VECTOR(1536) para embeddings. A extensão pgvector pode não estar disponível em todos os ambientes de desenvolvimento.

**Opções consideradas**:
1. Requerer pgvector em todos os ambientes
2. Import condicional com fallback para Text
3. Tabelas de embedding em módulo separado opcional

**Decisão**: Opção 2 — Import condicional do `pgvector.sqlalchemy.Vector` com fallback para `Text`.

**Razão**: Permite desenvolvimento e testes sem instalar pgvector localmente. Em produção com Supabase/Neon, pgvector está disponível nativamente.

**Impacto**: `app/infrastructure/models/conversation.py` usa `try/except ImportError` para Vector.
