# Especificação de Arquitetura — Plataforma Multi-Tenant de Chatbot com IA

**Versão:** 1.0  
**Data:** Junho 2025  
**Status:** Referência imutável de arquitetura

---

## Sumário

1. [Visão Geral do Sistema](#1-visão-geral-do-sistema)
2. [Stack Tecnológica](#2-stack-tecnológica)
3. [Arquitetura em Camadas](#3-arquitetura-em-camadas)
4. [Fluxo de Processamento de Mensagens](#4-fluxo-de-processamento-de-mensagens)
5. [Normalização de Webhooks Multi-Fonte](#5-normalização-de-webhooks-multi-fonte)
6. [Modelagem de Dados](#6-modelagem-de-dados)
7. [Design Patterns Aplicados](#7-design-patterns-aplicados)
8. [Gestão de Contexto Conversacional](#8-gestão-de-contexto-conversacional)
9. [Observabilidade](#9-observabilidade)
10. [Infraestrutura e Free Tiers](#10-infraestrutura-e-free-tiers)
11. [Estrutura de Pastas](#11-estrutura-de-pastas)

---

## 1. Visão Geral do Sistema

A plataforma é um servidor de IA multi-tenant responsável por receber mensagens de múltiplos canais (WhatsApp via Evolution API, Kommo CRM, e provedores futuros), processá-las com pipelines de atendimento configuráveis por cliente, e responder de forma assíncrona.

Cada cliente (tenant) possui configuração de pipeline própria, armazenada como JSONB no banco de dados. O servidor lê essa configuração em runtime e monta dinamicamente a cadeia de processamento correspondente, sem necessidade de código específico por cliente.

**Princípios não-negociáveis:**

- Resposta imediata de `200 OK` a qualquer webhook recebido, antes de qualquer processamento.
- Nenhuma regra de negócio fora da camada de domínio.
- A camada de domínio não importa nada das camadas de entrypoint ou aplicação.
- Infraestrutura é detalhe: trocar banco, broker ou provedor de LLM não altera lógica de negócio.
- Todo processamento assíncrono é idempotente.

---

## 2. Stack Tecnológica

### 2.1 Backend

| Componente | Tecnologia | Justificativa |
|---|---|---|
| Linguagem | Python 3.12+ | Ecossistema nativo de IA; SDKs de LLMs, embeddings e frameworks de agente |
| API Gateway | FastAPI | Async nativo, Type Hints, Pydantic integrado, Swagger automático |
| Task Queue | Celery | Processamento paralelo, retry configurável, suporte a múltiplos brokers |
| Broker | Redis (Upstash) | In-memory, sub-milissegundo; Upstash para billing por requisição no início |
| Validação | Pydantic v2 | Validação e serialização de JSONB, payloads de webhook e contratos internos |
| ORM | SQLAlchemy 2.0 (async) | Suporte a múltiplas conexões de banco, queries async, migrations via Alembic |

### 2.2 Bancos de Dados

| Banco | Provedor (free tier) | Dados armazenados |
|---|---|---|
| PostgreSQL principal | Neon ou Supabase | Tenants, configuração JSONB, histórico de conversas, auditoria |
| PostgreSQL operacional | Railway ou PlanetScale | Mensagens brutas recebidas, NormalizedMessage, status de processamento |
| Documento (NoSQL) | MongoDB Atlas ou Firestore | Logs estruturados, eventos, métricas, analytics |

> **Estratégia de free tiers:** cada banco armazena um tipo distinto de dado. Um mesmo tenant tem registros distribuídos entre os bancos, mas cada worker sabe exatamente em qual banco buscar cada tipo de informação via `StorageRouter`. Quando o volume justificar um banco único pago, a migração é pontual no `StorageRouter` — o restante do código permanece intocado.

### 2.3 Infraestrutura de Hospedagem

| Serviço | Tecnologia | Uso |
|---|---|---|
| API + Workers | Fly.io ou Railway | Containers Docker para FastAPI e Celery workers |
| Entrada de webhooks | Cloudflare Workers | Edge layer: rate limiting, DDoS protection, roteamento antes do servidor |
| Cache e broker | Upstash Redis | Serverless Redis com billing por requisição |
| Monitoramento de filas | Flower | Dashboard web do Celery |
| Analytics interno | Metabase | Conectado ao PostgreSQL principal para dashboards operacionais |

### 2.4 Frameworks de IA

| Componente | Tecnologia |
|---|---|
| Orquestração de agentes | LangGraph (preferencial) ou LangChain |
| Provedores de LLM | OpenAI, Anthropic, Google Gemini (via Strategy Pattern) |

> LangGraph é preferível ao LangChain completo para pipelines com ramificação condicional. Para etapas simples de geração de texto, chamar o SDK diretamente é mais fácil de depurar e manter do que usar abstrações do LangChain.

---

## 3. Arquitetura em Camadas

A arquitetura adota um modelo em quatro camadas com dependência unidirecional: camadas superiores dependem das inferiores, nunca o contrário. O domínio é completamente isolado.

```
┌─────────────────────────────────────────────────────────┐
│  ENTRYPOINT                                             │
│  FastAPI · Adapters de webhook · Pydantic · 200 OK     │
└───────────────────────┬─────────────────────────────────┘
                        │ enfileira tarefa
┌───────────────────────▼─────────────────────────────────┐
│  APLICAÇÃO                                              │
│  Celery Workers · orquestração de fluxo · retry/DLQ    │
└───────────────────────┬─────────────────────────────────┘
                        │ chama
┌───────────────────────▼─────────────────────────────────┐
│  DOMÍNIO                                                │
│  PipelineFactory · Chain of Steps · AIProvider         │
│  (sem imports de FastAPI, Celery ou SQLAlchemy)        │
└───────────────────────┬─────────────────────────────────┘
                        │ usa
┌───────────────────────▼─────────────────────────────────┐
│  INFRAESTRUTURA                                         │
│  PostgreSQL · Redis · MongoDB · APIs externas          │
└─────────────────────────────────────────────────────────┘
```

**Regra de ouro:** o diretório `domain/` nunca importa de `entrypoint/`, `application/` ou `infrastructure/`. Qualquer violação dessa regra é um bug de arquitetura.

### 3.1 Responsabilidades por Camada

**Entrypoint**
- Receber e validar payloads de webhook via Pydantic.
- Delegar ao Adapter correto para normalização.
- Gravar registro bruto com status `pending` no banco operacional.
- Enfileirar tarefa no Redis.
- Retornar `200 OK` imediatamente — sem processamento de negócio.

**Aplicação**
- Receber tarefa da fila.
- Buscar configuração do tenant no banco principal.
- Chamar `PipelineFactory` para montar o pipeline.
- Executar a chain e persistir resultado.
- Gerenciar retry, dead letter queue e logging de execução.

**Domínio**
- Toda lógica de negócio: regras de atendimento, decisões de fluxo, chamadas ao LLM.
- Sem dependência de frameworks externos. Testável com `pytest` puro, sem banco ou fila.

**Infraestrutura**
- Implementações concretas de repositórios, clientes HTTP externos, cache.
- `StorageRouter` resolve qual banco físico serve cada operação.
- Adaptadores para cada provedor de LLM.

---

## 4. Fluxo de Processamento de Mensagens

```
Provedor externo
      │
      │  POST /webhooks/{provider}
      ▼
┌─────────────────┐
│  Cloudflare     │  Rate limiting, DDoS protection
│  Workers        │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  FastAPI        │  1. Valida payload (Pydantic)
│  Gateway        │  2. Checa deduplicação (Redis, TTL 24h)
│                 │  3. Grava registro bruto (status: pending)
│                 │  4. Enfileira tarefa no Redis
│                 │  5. Retorna 200 OK
└────────┬────────┘
         │  tarefa enfileirada
         ▼
┌─────────────────┐
│  Redis          │  Broker da fila Celery
│  (Upstash)      │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  Celery Worker  │  1. Busca config do tenant (PostgreSQL principal)
│                 │  2. Resolve sessão conversacional (Redis)
│                 │  3. Instancia PipelineFactory
│                 │  4. Executa Chain of Steps
│                 │  5. Persiste resultado e histórico
│                 │  6. Atualiza status da mensagem
└─────────────────┘
```

**Deduplicação obrigatória:** antes de enfileirar, o gateway verifica no Redis se o `message_id` já foi processado. Retorna `200 OK` mesmo para duplicatas — sem re-enfileirar.

**Sequência de resposta do gateway (imutável):**

1. Receber request
2. Validar payload — rejeitar com `422` se inválido
3. Gravar registro bruto com `status = pending`
4. Checar deduplicação no Redis
5. Enfileirar tarefa (operação in-memory, < 1ms)
6. Retornar `200 OK`

---

## 5. Normalização de Webhooks Multi-Fonte

Cada provedor de webhook envia payloads em formatos completamente diferentes. A camada de normalização converte qualquer formato externo para um objeto interno padronizado (`NormalizedMessage`) antes de enfileirar.

### 5.1 Adapter Pattern por Provedor

```
POST /webhooks/evolution  ──►  EvolutionAdapter  ──►  NormalizedMessage
POST /webhooks/kommo      ──►  KommoAdapter      ──►  NormalizedMessage
POST /webhooks/{novo}     ──►  {NovoAdapter}     ──►  NormalizedMessage
```

Adicionar suporte a um novo provedor consiste em:
1. Implementar um novo Adapter seguindo a interface `WebhookAdapter`.
2. Registrá-lo no `AdapterRegistry`.
3. Zero alteração no código de negócio, workers ou domínio.

### 5.2 Schema do NormalizedMessage

```python
class NormalizedMessage(BaseModel):
    message_id: str          # ID único para deduplicação
    tenant_id: UUID          # resolvido pelo Adapter via webhook_sources
    channel: ChannelEnum     # WHATSAPP | KOMMO | TELEGRAM | ...
    sender_id: str           # identificador do remetente no canal de origem
    content_type: ContentTypeEnum  # TEXT | AUDIO | IMAGE | DOCUMENT | BUTTON_REPLY
    content: str             # texto ou URL do conteúdo
    timestamp: datetime      # UTC normalizado
    raw_payload: dict        # payload original completo para auditoria
    correlation_id: UUID     # gerado no gateway; percorre toda a cadeia
```

### 5.3 Resolução de tenant_id

A tabela `webhook_sources` mapeia identificadores de instância para tenants:

```
webhook_sources
  source_key    (ex: instanceName da Evolution, account_id do Kommo)
  tenant_id     FK para tenants
  provider      enum do provedor
  is_active     bool
```

O Adapter consulta essa tabela com cache no Redis (TTL de 5 minutos). Adicionar um novo cliente é inserir um registro nessa tabela — sem deploy.

---

## 6. Modelagem de Dados

### 6.1 Tabelas Principais (PostgreSQL principal)

```sql
-- Tenants e configuração
tenants
  id              UUID PK
  name            VARCHAR
  config          JSONB        -- pipeline, módulos, regras de negócio
  schema_version  INTEGER      -- controle de migração do JSONB
  is_active       BOOLEAN
  created_at      TIMESTAMPTZ

-- Sessões de conversa
conversations
  id              UUID PK
  tenant_id       UUID FK
  session_id      VARCHAR      -- derivado de (tenant_id + sender_id + channel)
  channel         VARCHAR
  sender_id       VARCHAR
  started_at      TIMESTAMPTZ
  ended_at        TIMESTAMPTZ

-- Histórico de mensagens
messages
  id              UUID PK
  conversation_id UUID FK
  role            VARCHAR      -- user | assistant | system
  content         TEXT
  timestamp       TIMESTAMPTZ
  latency_ms      INTEGER
  tokens_used     INTEGER
  cost_usd        NUMERIC(10,6)
  provider        VARCHAR      -- qual LLM respondeu

-- Mapeamento de instâncias para tenants
webhook_sources
  id              UUID PK
  source_key      VARCHAR UNIQUE
  tenant_id       UUID FK
  provider        VARCHAR
  is_active       BOOLEAN
```

### 6.2 Estrutura do JSONB de Configuração

```json
{
  "schema_version": 2,
  "pipeline": {
    "steps": ["welcome", "ai_chat", "human_handoff"],
    "active_modules": {
      "ai_chat": true,
      "human_handoff": true,
      "payments": false
    }
  },
  "ai": {
    "provider": "openai",
    "model": "gpt-4o",
    "fallback_provider": "anthropic",
    "system_prompt": "Você é um assistente de atendimento da empresa X.",
    "max_tokens": 1024,
    "temperature": 0.7
  },
  "session": {
    "ttl_minutes": 30,
    "max_history_turns": 20
  }
}
```

> O campo `schema_version` é obrigatório. Toda alteração estrutural no JSONB incrementa essa versão e requer script de migração de dados para registros existentes. Modelos Pydantic devem definir `default` para todos os campos opcionais para garantir retrocompatibilidade com versões anteriores.

### 6.3 Índices GIN Obrigatórios

```sql
-- Para queries que filtram dentro do JSONB
CREATE INDEX idx_tenants_config ON tenants USING GIN (config);
CREATE INDEX idx_tenants_active_modules
  ON tenants USING GIN ((config -> 'pipeline' -> 'active_modules'));
```

---

## 7. Design Patterns Aplicados

### 7.1 Adapter Pattern — Normalização de Webhooks

Converte payloads externos heterogêneos para `NormalizedMessage`. Interface comum `WebhookAdapter` com método `normalize(raw_payload) -> NormalizedMessage`. Cada provedor tem sua implementação isolada e testável independentemente.

### 7.2 Factory Pattern — Montagem de Pipeline

`PipelineFactory` recebe o `tenant_id`, busca o JSONB de configuração e instancia os objetos do pipeline correto em runtime. O worker nunca sabe quais módulos um tenant tem ativos — a Factory resolve isso.

### 7.3 Strategy Pattern — Provedores de LLM e Storage

**AIProvider:** interface `generate_response(messages, config) -> str` implementada por `OpenAIProvider`, `AnthropicProvider`, `GeminiProvider`. O pipeline chama a interface — nunca a implementação concreta.

Fallback automático: se o provider primário retornar erro 429 ou 500, o worker tenta o `fallback_provider` configurado no JSONB do tenant, com backoff exponencial (1s, 2s, 4s, 8s).

**StorageRouter:** resolve qual banco físico serve cada tipo de operação.

```python
class StorageRouter:
    def get_primary(self, tenant_id: UUID) -> AsyncSession:
        # config, histórico, auditoria
        ...
    def get_operational(self, tenant_id: UUID) -> AsyncSession:
        # mensagens brutas, status de processamento
        ...
    def get_logs(self) -> MongoCollection:
        # eventos, métricas, analytics
        ...
```

### 7.4 Chain of Responsibility — Steps do Pipeline

Cada etapa de atendimento é um `Step` independente herdando de `BaseStep`:

```
WelcomeStep -> AIStep -> HumanHandoffStep -> ...
```

O pipeline lê os `steps` ativos do JSONB e monta a chain em memória. Steps não contratados são simplesmente omitidos — sem condicionais espalhados pelo código.

**Requisito de testabilidade:** cada Step deve ter testes unitários independentes com entradas e saídas explícitas. A montagem da chain deve ser testada com fixtures de JSONB representando configurações reais (mínima, máxima, casos-limite).

---

## 8. Gestão de Contexto Conversacional

### 8.1 Sessão Ativa (Redis)

- `session_id` é derivado de `hash(tenant_id + sender_id + channel)`.
- O histórico da sessão ativa é armazenado no Redis com TTL configurável por tenant (padrão: 30 minutos de inatividade).
- Expiração do TTL encerra a sessão. A próxima mensagem inicia uma nova sessão.
- O Redis é o cache de contexto ativo — não é o sistema de verdade.

### 8.2 Persistência (PostgreSQL)

Todas as mensagens (entrada e saída) são gravadas no PostgreSQL principal para auditoria, análise e retreinamento. A tabela `messages` registra `tokens_used` e `cost_usd` por interação, viabilizando cálculo de custo real por tenant e modelos de precificação baseados em uso.

### 8.3 Resumo de Sessão (opcional por tenant)

Quando configurado no JSONB, ao expirar o TTL, o worker gera um resumo da conversa via LLM e o persiste na tabela `conversations`. A sessão seguinte pode carregar esse resumo como contexto inicial, mantendo continuidade para atendimentos longos.

---

## 9. Observabilidade

### 9.1 Correlation ID

Todo request recebe um `correlation_id` (UUID v4) gerado no gateway no momento do recebimento. Esse ID percorre toda a cadeia:

```
Gateway (geração) → Redis (campo da tarefa) → Worker → cada Step → chamada LLM → resposta ao canal
```

Nenhum log deve ser emitido sem o `correlation_id` presente.

### 9.2 Structured Logging

Todos os logs em formato JSON. Schema mínimo obrigatório:

```json
{
  "timestamp": "2025-06-01T14:22:00.000Z",
  "level": "INFO",
  "service": "worker",
  "correlation_id": "uuid",
  "tenant_id": "uuid",
  "step": "AIStep",
  "message": "LLM response generated",
  "latency_ms": 842
}
```

Ferramentas compatíveis: Datadog, Grafana Loki, AWS CloudWatch, ELK Stack.

### 9.3 Monitoramento de Filas Celery

Métricas obrigatórias:

| Métrica | Alerta |
|---|---|
| Tamanho da fila | > N mensagens por > X minutos |
| Taxa de erro por tipo de tarefa | > Y% nas últimas Z horas |
| Latência fim-a-fim | > SLA definido por tenant |
| Falha consecutiva de LLM primário | Acionar fallback ou alerta de indisponibilidade |

Ferramenta mínima: Flower. Produção: Prometheus + Grafana.

### 9.4 Setup Operacional do Celery

Configurações obrigatórias antes de ir para produção:

- **Serializer:** JSON (nunca pickle — risco de segurança).
- **Dead Letter Queue:** tarefas que excedem `max_retries` são movidas para fila `dlq.{task_name}`, nunca descartadas silenciosamente.
- **Retry com backoff:** `autoretry_for`, `max_retries=3`, `retry_backoff=True`.
- **Persistência do broker:** Redis com AOF habilitado para não perder a fila em reinicialização.
- **Monitoramento:** Flower em produção, integrado ao Prometheus para alertas.

---

## 10. Infraestrutura e Free Tiers

### 10.1 Limites Conhecidos

| Serviço | Free Tier | Dado armazenado |
|---|---|---|
| Neon (PostgreSQL) | 512 MB | Tenants, config, histórico, auditoria |
| Railway (PostgreSQL) | 5 GB | Mensagens brutas, NormalizedMessage |
| MongoDB Atlas | 512 MB | Logs, eventos, métricas |
| Upstash Redis | 10.000 req/dia | Sessões, broker, cache, deduplicação |
| Fly.io / Railway | ~$0 até certo uso | API + Workers |

### 10.2 Estratégia de Escalonamento

O `StorageRouter` abstrai completamente qual banco físico está sendo usado. Quando um free tier atingir o limite ou quando o volume justificar um banco único pago:

1. Provisionar novo banco.
2. Executar migração de dados pontual.
3. Atualizar as strings de conexão no `StorageRouter`.
4. Zero alteração em qualquer outra parte do código.

---

## 11. Estrutura de Pastas

A estrutura abaixo é **imutável** — definida uma vez e não alterada durante o desenvolvimento ou manutenção. Novos módulos e funcionalidades são adicionados dentro dessa estrutura, nunca reestruturando-a.

```
project/
├── pyproject.toml
├── .env.example
├── .env
├── docker-compose.yml
├── Dockerfile
├── alembic.ini
│
├── alembic/
│   ├── env.py
│   └── versions/
│
├── app/
│   │
│   ├── entrypoint/
│   │   ├── __init__.py
│   │   ├── main.py                  # instância FastAPI, registro de routers
│   │   ├── dependencies.py          # injeção de dependências (DB, StorageRouter, etc.)
│   │   │
│   │   ├── webhooks/
│   │   │   ├── __init__.py
│   │   │   ├── router.py            # POST /webhooks/{provider}
│   │   │   ├── adapters/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── base.py          # interface WebhookAdapter
│   │   │   │   ├── evolution.py     # EvolutionAdapter
│   │   │   │   ├── kommo.py         # KommoAdapter
│   │   │   │   └── registry.py      # AdapterRegistry
│   │   │   └── schemas.py           # NormalizedMessage e enums de entrada
│   │   │
│   │   └── health/
│   │       ├── __init__.py
│   │       └── router.py            # GET /health
│   │
│   ├── application/
│   │   ├── __init__.py
│   │   ├── celery.py                # instância e configuração do Celery
│   │   │
│   │   └── tasks/
│   │       ├── __init__.py
│   │       └── process_message.py   # task principal: orquestra domínio e infra
│   │
│   ├── domain/
│   │   ├── __init__.py
│   │   │
│   │   ├── pipeline/
│   │   │   ├── __init__.py
│   │   │   ├── factory.py           # PipelineFactory
│   │   │   ├── base_step.py         # BaseStep (interface da chain)
│   │   │   └── steps/
│   │   │       ├── __init__.py
│   │   │       ├── welcome.py
│   │   │       ├── ai_chat.py
│   │   │       └── human_handoff.py
│   │   │
│   │   ├── ai/
│   │   │   ├── __init__.py
│   │   │   ├── base_provider.py     # interface AIProvider
│   │   │   └── schemas.py           # AIRequest, AIResponse
│   │   │
│   │   ├── conversation/
│   │   │   ├── __init__.py
│   │   │   ├── session.py           # lógica de sessão e histórico
│   │   │   └── schemas.py           # Message, Conversation
│   │   │
│   │   └── tenant/
│   │       ├── __init__.py
│   │       ├── config.py            # TenantConfig, validação do JSONB
│   │       └── schemas.py           # modelos Pydantic do JSONB
│   │
│   └── infrastructure/
│       ├── __init__.py
│       │
│       ├── storage/
│       │   ├── __init__.py
│       │   ├── router.py            # StorageRouter (Strategy por tipo de operação)
│       │   ├── primary.py           # conexão PostgreSQL principal (Neon/Supabase)
│       │   └── operational.py       # conexão PostgreSQL operacional (Railway)
│       │
│       ├── cache/
│       │   ├── __init__.py
│       │   └── redis.py             # cliente Redis (Upstash), sessões, dedup
│       │
│       ├── ai_providers/
│       │   ├── __init__.py
│       │   ├── openai.py            # OpenAIProvider implements AIProvider
│       │   ├── anthropic.py         # AnthropicProvider implements AIProvider
│       │   └── gemini.py            # GeminiProvider implements AIProvider
│       │
│       ├── logs/
│       │   ├── __init__.py
│       │   └── mongo.py             # cliente MongoDB/Firestore para logs e eventos
│       │
│       └── models/
│           ├── __init__.py
│           ├── tenant.py            # SQLAlchemy model: tenants, webhook_sources
│           ├── conversation.py      # SQLAlchemy model: conversations, messages
│           └── message_queue.py     # SQLAlchemy model: mensagens operacionais
│
└── tests/
    ├── __init__.py
    ├── conftest.py                  # fixtures globais
    │
    ├── unit/
    │   ├── domain/
    │   │   ├── pipeline/            # testes de cada Step isolado
    │   │   ├── ai/                  # testes de AIProvider com mock
    │   │   └── tenant/              # testes de validação do JSONB
    │   └── entrypoint/
    │       └── adapters/            # testes de cada WebhookAdapter com fixtures de payload
    │
    └── integration/
        ├── test_webhook_flow.py     # fluxo completo: webhook → fila → worker → resposta
        └── test_storage_router.py   # roteamento correto por tipo de operação
```

### 11 Regras da Estrutura

- `domain/` **nunca** importa de `entrypoint/`, `application/` ou `infrastructure/`.
- `entrypoint/` e `application/` importam de `domain/` e `infrastructure/`.
- Novos provedores de webhook: apenas adicionar arquivo em `entrypoint/webhooks/adapters/` e registrar no `registry.py`.
- Novos Steps do pipeline: apenas adicionar arquivo em `domain/pipeline/steps/`.
- Novos provedores de LLM: apenas adicionar arquivo em `infrastructure/ai_providers/`.
- Nenhum arquivo fora de `tests/` deve importar de `tests/`.