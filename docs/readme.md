# ESPECIFICAÇÃO DE ARQUITETURA

Plataforma Multi-Tenant de Chatbot com IA

Versão 1.2 — Junho 2025
Status: Referência imutável de arquitetura

---

# Sumário

---

# 1. Visão Geral do Sistema

A plataforma é um servidor de IA multi-tenant responsável por receber mensagens de múltiplos canais (WhatsApp via Evolution API, Kommo CRM, e provedores futuros), processá-las com pipelines de atendimento configuráveis por cliente, e responder de forma assíncrona.

Cada cliente (tenant) possui configuração de pipeline própria, armazenada como JSONB no banco de dados. O servidor lê essa configuração em runtime e monta dinamicamente a cadeia de processamento correspondente, sem necessidade de código específico por cliente.

## Princípios não-negociáveis

- Resposta imediata de 200 OK a qualquer webhook recebido, antes de qualquer processamento.
- Nenhuma regra de negócio fora da camada de domínio.
- A camada de domínio não importa nada das camadas de entrypoint ou aplicação.
- Infraestrutura é detalhe: trocar banco, broker ou provedor de LLM não altera lógica de negócio.
- Todo processamento assíncrono é idempotente.
- Nenhum log pode ser emitido sem correlation_id presente.

---

# 2. Stack Tecnológica

## 2.1 Backend

| Componente | Tecnologia | Justificativa |
|------------|------------|---------------|
| Linguagem | Python 3.12+ | Ecossistema nativo de IA; SDKs de LLMs, embeddings e frameworks de agente |
| API Gateway | FastAPI | Async nativo, Type Hints, Pydantic integrado, Swagger automático |
| Task Queue | Celery | Processamento paralelo, retry configurável, suporte a múltiplos brokers |
| Broker | Redis (Upstash) | In-memory, sub-milissegundo; Upstash para billing por requisição no início |
| Validação | Pydantic v2 | Validação e serialização de JSONB, payloads de webhook e contratos internos |
| ORM | SQLAlchemy 2.0 (async) | Suporte a múltiplas conexões de banco, queries async, migrations via Alembic |

## 2.2 Bancos de Dados e Estratégia de Free Tiers

A estratégia de free tiers distribui os dados por tipo de informação em instâncias distintas. O critério de separação é tipo de dado — nunca por cliente ou por provedor de webhook.

Cada tenant tem registros em todos os bancos, mas cada worker sabe exatamente em qual banco buscar cada tipo de informação via StorageRouter.

| Banco | Provedor (free tier) | Dados armazenados |
|---------|---------------------|-------------------|
| PostgreSQL principal | Neon ou Supabase (512 MB) | Tenants, configuração JSONB, histórico de conversas, auditoria, dados_cliente |
| PostgreSQL operacional | Railway (5 GB) | Mensagens brutas recebidas (message_queue), NormalizedMessage, status de processamento |
| Documento (NoSQL) | MongoDB Atlas (512 MB) | Logs estruturados, eventos, métricas, analytics |
| Cache / Broker | Upstash Redis | Sessões conversacionais (TTL), deduplicação, cache webhook_sources, broker Celery |

### Decisão de arquitetura: critério de separação de banco

O critério de separação é tipo de dado — não origem do webhook, não identidade do tenant.

#### Por que não separar por tenant

- Um mesmo worker sempre precisa de dados de camadas diferentes do mesmo tenant (configuração + histórico de conversa).
- Separar por tenant criaria duas conexões obrigatórias em toda operação — acoplamento real, não teórico.

#### Por que não separar por origem de webhook

- O mesmo tenant pode receber mensagens via Evolution e via Kommo.
- Separar por origem espalharia os dados de um tenant em múltiplos bancos sem critério técnico, tornando impossível reconstruir o histórico completo de uma conversa.

#### Consolidação futura

Quando o volume justificar um banco único pago, basta atualizar as strings de conexão no StorageRouter.

Zero alteração em qualquer outra parte do código.

## 2.3 Infraestrutura de Hospedagem

| Serviço | Tecnologia | Uso |
|----------|-----------|-----|
| API + Workers | Fly.io ou Railway | Containers Docker para FastAPI e Celery workers |
| Entrada de webhooks | Cloudflare Workers | Edge layer: rate limiting, DDoS protection, roteamento antes do servidor principal |
| Cache e broker | Upstash Redis | Serverless Redis com billing por requisição |
| Monitoramento de filas | Flower | Dashboard web do Celery. Em produção: Prometheus + Grafana |
| Analytics interno | Metabase | Conectado ao PostgreSQL principal para dashboards operacionais |

## 2.4 Frameworks de IA

| Componente | Tecnologia | Nota |
|------------|------------|------|
| Orquestração de agentes | LangGraph (preferencial) | Preferível ao LangChain completo para pipelines com ramificação condicional |
| Alternativa simples | SDK direto (OpenAI, Anthropic) | Para etapas simples de geração de texto, mais fácil de depurar que LangChain |
| Provedores de LLM | OpenAI, Anthropic, Gemini | Intercambiáveis via Strategy Pattern (AIProvider). Sem vendor lock-in |

## 2.5 Decisão de Arquitetura: Não DDD, Não MVC

A arquitetura adota um modelo em camadas pragmático.

DDD e MVC foram avaliados e descartados:

- MVC é uma arquitetura de apresentação — nasceu para aplicações onde o servidor renderiza views. Não se aplica a uma API assíncrona orientada a eventos.
- DDD é poderoso mas tem custo alto de estrutura (Aggregates, Value Objects, Domain Events, Repositories com interfaces explícitas). Para equipe pequena em estágio inicial, o overhead atrasa mais do que ajuda.

A arquitetura em camadas pragmática captura os conceitos úteis do DDD (isolamento do domínio, inversão de dependência) sem o cerimonial.

Quando o projeto crescer e a equipe quiser adotar DDD de verdade, a migração será natural porque a separação já existe.

---

# 3. Arquitetura em Camadas

A arquitetura adota um modelo em quatro camadas com dependência unidirecional: camadas superiores dependem das inferiores, nunca o contrário.

O domínio é completamente isolado.

+---------------------------------------------------------+
| ENTRYPOINT                                               |
| FastAPI * Adapters de webhook * Pydantic * 200 OK       |
+------------------------+--------------------------------+
                         |
                         | enfileira tarefa
                         v
+---------------------------------------------------------+
| APLICAÇÃO                                                |
| Celery Workers * orquestração de fluxo * retry/DLQ      |
+------------------------+--------------------------------+
                         |
                         | chama
                         v
+---------------------------------------------------------+
| DOMÍNIO                                                  |
| PipelineFactory * Chain of Steps * AIProvider           |
| (sem imports de FastAPI, Celery ou SQLAlchemy)          |
+------------------------+--------------------------------+
                         |
                         | usa
                         v
+---------------------------------------------------------+
| INFRAESTRUTURA                                           |
| PostgreSQL * Redis * MongoDB * APIs externas            |
+---------------------------------------------------------+

## Regra de ouro

O diretório domain/ NUNCA importa de entrypoint/, application/ ou infrastructure/.

Qualquer violação dessa regra é um bug de arquitetura, não um estilo ruim.

### Imports permitidos por camada

entrypoint
-> pode importar de: application, domain, infrastructure

application
-> pode importar de: domain, infrastructure

domain
-> não importa de NENHUMA outra camada do projeto

infrastructure
-> importa de: domain (somente schemas e interfaces)

# 3.1 Responsabilidades por Camada

## Entrypoint

- Receber e validar payloads de webhook via Pydantic.
- Delegar ao Adapter correto para normalização.
- Resolver tenant_id via tabela webhook_sources (cache Redis TTL 5 min).
- Gravar registro bruto com status pending no banco operacional.
- Checar deduplicação no Redis antes de enfileirar.
- Enfileirar tarefa no Redis.
- Retornar 200 OK imediatamente — sem processamento de negócio.

## Aplicação

- Receber tarefa da fila.
- Buscar configuração do tenant no banco principal.
- Chamar PipelineFactory para montar o pipeline.
- Executar a chain e persistir resultado.
- Gerenciar retry, dead letter queue e logging de execução.

## Domínio

- Toda lógica de negócio: regras de atendimento, decisões de fluxo, chamadas ao LLM.
- Sem dependência de frameworks externos.
- Testável com pytest puro, sem banco ou fila.

## Infraestrutura

- Implementações concretas de repositórios, clientes HTTP externos, cache.
- StorageRouter resolve qual banco físico serve cada operação — único ponto de mudança para consolidar bancos.
- Adaptadores para cada provedor de LLM (implementam interface do domínio).

---

# 4. Fluxo de Processamento de Mensagens

Provedor externo (Evolution API / Kommo / futuro)

|
| POST /webhooks/{provider}
v

+-----------------+
| Cloudflare      |
| Workers         |
+--------+--------+
         |
         v

+-----------------+
| FastAPI Gateway |
+--------+--------+
         |
         v

+-----------------+
| Redis (Upstash) |
+--------+--------+
         |
         v

+-----------------+
| Celery Worker   |
+-----------------+

## Fluxo detalhado

### Gateway

1. Adapter identifica provedor pela rota
2. Adapter extrai source_key do payload
3. Lookup webhook_sources → resolve tenant_id
   (cache Redis TTL 5 min; miss = hit no banco)
4. Valida payload (Pydantic) → 422 se inválido
5. Checa deduplicação (Redis TTL 24h por message_id)
6. Grava registro bruto (status: pending)
7. Enfileira NormalizedMessage no Redis
8. Retorna 200 OK

### Worker

1. Busca config do tenant (PostgreSQL principal)
2. Resolve sessão conversacional (Redis TTL)
3. Instancia PipelineFactory
4. Executa Chain of Steps
5. Persiste resultado e histórico
6. Atualiza status da mensagem

## Sequência de resposta do gateway (imutável)

1. Receber request
2. Identificar provedor pela rota (/webhooks/{provider})
3. Extrair source_key do payload (instanceName, account_id, etc.)
4. Resolver tenant_id via webhook_sources (Redis cache → banco)
5. Validar payload com Pydantic — rejeitar com 422 se inválido
6. Checar deduplicação no Redis (TTL 24h por message_id)
7. Gravar registro bruto com status = pending
8. Enfileirar tarefa (operação in-memory, < 1ms)
9. Retornar 200 OK

### Regra importante

As etapas 2–4 ocorrem antes da validação de negócio.

Sem tenant_id resolvido, a mensagem é descartada com log de erro — nunca enfileirada.

---

# 5. Normalização de Webhooks Multi-Fonte

Cada provedor de webhook envia payloads em formatos completamente diferentes.

A camada de normalização converte qualquer formato externo para um objeto interno padronizado (NormalizedMessage) antes de enfileirar.

## 5.1 O Problema: N Clientes x M Provedores

O modelo anterior (n8n com um workflow por cliente) acoplava rota com identidade do cliente.

Com 50 clientes, haveria 50 rotas para manter.

Cada novo cliente exigia alteração de configuração ou código.

### Antipadrão descartado

Um endpoint por cliente:

POST /webhooks/cliente_a
POST /webhooks/cliente_b

Replica em Python o mesmo problema que existia no n8n:

- custo de manutenção linear com o número de clientes
- um bug de parsing em mensagem de áudio precisaria ser corrigido em todos os handlers

## 5.2 Solução: Rota por Provedor + Lookup por source_key

O sistema usa uma rota fixa por provedor.

A identidade do tenant é resolvida dentro do Adapter a partir de um identificador presente no próprio payload — não da URL.

| Rota | Adapter | source_key extraído | Exemplo |
|--------|---------|--------------------|----------|
| POST /webhooks/evolution | EvolutionAdapter | instanceName | empresa_a_producao |
| POST /webhooks/kommo | KommoAdapter | account_id | 12345 |
| POST /webhooks/{novo} | NovoAdapter | campo específico | varia |

O source_key é consultado na tabela webhook_sources para resolver o tenant_id.

Adicionar um novo cliente é apenas inserir um registro nessa tabela.

Sem deploy.
Sem alteração de código.

## 5.3 Cache de Resolução de tenant_id

Para evitar hit no banco a cada mensagem:

### Redis

Chave:

webhook_source:{source_key}

Valor:

tenant_id (UUID)

TTL:

5 minutos

### Fluxo

- Miss → consulta webhook_sources
- Resultado armazenado em cache
- Expiração automática após TTL

Atualizações propagam em até 5 minutos.

## 5.4 Adapter Pattern por Provedor

POST /webhooks/evolution
→ EvolutionAdapter
→ NormalizedMessage

POST /webhooks/kommo
→ KommoAdapter
→ NormalizedMessage

POST /webhooks/{novo}
→ NovoAdapter
→ NormalizedMessage

### Adicionar novo provedor

1. Implementar Adapter seguindo WebhookAdapter
2. Registrar no AdapterRegistry
3. Zero alteração em domínio, workers ou negócio

## 5.5 Schema do NormalizedMessage

class NormalizedMessage(BaseModel):

    message_id: str
    # ID único para deduplicação

    tenant_id: UUID
    # resolvido via webhook_sources

    channel: ChannelEnum
    # WHATSAPP | KOMMO | TELEGRAM ...

    sender_id: str
    # identificador do remetente

    content_type: ContentTypeEnum
    # TEXT | AUDIO | IMAGE | DOCUMENT | BUTTON_REPLY

    content: str
    # texto ou URL

    timestamp: datetime
    # UTC normalizado

    raw_payload: dict
    # payload completo para auditoria

    correlation_id: UUID
    # gerado no gateway

---

# 6. Modelagem de Dados

## 6.1 PostgreSQL Principal (Neon / Supabase)

Armazena:

- configuração dos tenants
- histórico de conversas
- dados de clientes

Free tier: 512 MB

---

### Tabela tenants

| Coluna | Tipo | Nullable | Descrição |
|----------|------|-----------|------------|
| id | UUID | NOT NULL PK | Identificador único |
| name | TEXT | NOT NULL | Nome comercial |
| config | JSONB | NOT NULL DEFAULT '{}' | Configuração completa |
| schema_version | INTEGER | NOT NULL DEFAULT 1 | Versão do JSONB |
| is_active | BOOLEAN | NOT NULL DEFAULT true | Suspende processamento sem apagar dados |
| created_at | TIMESTAMPTZ | NOT NULL DEFAULT now() | Data de criação |
| updated_at | TIMESTAMPTZ | NOT NULL DEFAULT now() | Atualizado via trigger |

---

### Tabela webhook_sources

Tabela central para resolução de tenant_id.

| Coluna | Tipo | Descrição |
|----------|------|------------|
| id | UUID PK | Identificador |
| source_key | TEXT UNIQUE | instanceName, account_id etc |
| tenant_id | UUID FK | referência ao tenant |
| provider | TEXT | evolution, kommo, telegram |
| is_active | BOOLEAN DEFAULT true | habilita/desabilita |
| created_at | TIMESTAMPTZ | data de criação |

---

### Tabela chats

| Coluna | Tipo | Descrição |
|----------|------|------------|
| id | BIGSERIAL PK | legado |
| tenant_id | UUID FK | isolamento multi-tenant |
| phone | TEXT | telefone do lead |
| channel | TEXT DEFAULT 'whatsapp' | canal de origem |
| session_id | TEXT | hash(tenant_id + phone + channel) |
| correlation_id | UUID | rastreabilidade |
| etapa_followup | NUMERIC | legado |

| Coluna | Tipo | Descrição |
|----------|------|------------|
| atendimento_manual | BOOLEAN DEFAULT false | transbordo para humano |
| cliente_respondeu | TIMESTAMPTZ | última resposta |
| created_at | TIMESTAMPTZ | criação |
| updated_at | TIMESTAMPTZ | atualização |

---

### Tabela chat_messages

| Coluna | Tipo | Descrição |
|----------|------|------------|
| id | BIGSERIAL PK | legado |
| chat_id | BIGINT FK | referência a chats |
| tenant_id | UUID FK | desnormalizado para analytics |
| correlation_id | UUID | vincula logs |
| lead_id | TEXT | CRM externo |
| phone | TEXT | legado |
| user_message | TEXT | mensagem do lead |
| bot_message | TEXT | resposta gerada |
| message_type | TEXT | text, audio, image, document, button_reply |
| active | BOOLEAN DEFAULT true | legado |
| ai_provider | TEXT | provedor LLM |
| tokens_used | INTEGER | consumo |
| cost_usd | NUMERIC(10,6) | custo |
| latency_ms | INTEGER | latência |
| created_at | TIMESTAMPTZ | timestamp |

---

### Tabela dados_cliente

Campos universais permanecem como colunas.

Campos específicos de negócio são armazenados em JSONB.

| Coluna | Tipo | Descrição |
|----------|------|------------|
| id | BIGSERIAL PK | legado |
| tenant_id | UUID FK | isolamento multi-tenant |
| telefone | TEXT | INDEX obrigatório |
| nomewpp | TEXT | legado |
| como_chamar | TEXT | legado |
| lead_id | TEXT | CRM externo |
| contact_id | TEXT | CRM externo |
| atendimento_ia | BOOLEAN DEFAULT true | uso de IA |
| atendimento | TEXT | tipo de atendimento |
| venda_perdida | BOOLEAN DEFAULT false | legado |
| motivo_perda | TEXT | legado |
| tem_duplicata_kommo | BOOLEAN DEFAULT false | legado |
| dados_negocio | JSONB DEFAULT '{}' | campos customizados |
| created_at | TIMESTAMPTZ | criação |
| updated_at | TIMESTAMPTZ | atualização |

## Campos migrados para dados_negocio

Os seguintes campos do legado foram absorvidos:

- objetivos
- dores
- localizacao
- barco_anterior
- estagio
- possui_barco
- barco_falando
- funil
- porte_barco
- aberto_apresentacao

### Exemplo

{
  "estagio": "qualificado",
  "funil": "vendas",
  "possui_barco": "sim",
  "barco_anterior": "Focker 19",
  "porte_barco": "medio",
  "objetivos": "uso em familia",
  "localizacao": "SP"
}

Um tenant diferente (por exemplo, uma clínica) pode utilizar uma estrutura completamente diferente sem alterar o schema da tabela.

---

### documents e biblioteca_respostas (pgvector)

| Coluna | Tipo | Descrição |
|----------|------|------------|
| id | BIGSERIAL | PK |
| tenant_id | UUID FK | isolamento multi-tenant |
| content | TEXT | conteúdo |
| metadata | JSONB | metadados |
| embedding | VECTOR(1536) | embedding |
| is_active | BOOLEAN | apenas biblioteca_respostas |
| created_at | TIMESTAMPTZ | criação |

---

## 6.2 PostgreSQL Operacional (Railway)

Armazena:

- mensagens brutas
- status de processamento

Sem joins com banco principal.

Free tier: 5 GB.

### message_queue

| Coluna | Tipo | Descrição |
|----------|------|------------|
| id | UUID PK | identificador |
| correlation_id | UUID | gerado no gateway |
| tenant_id | UUID | não FK |
| provider | TEXT | evolution, kommo etc |
| message_id | TEXT | usado na deduplicação |
| raw_payload | JSONB | payload original |
| normalized_payload | JSONB | resultado do adapter |
| status | TEXT DEFAULT 'pending' | pending, processing, completed, failed, deduplicated |
| error_message | TEXT | erro |
| retry_count | INTEGER DEFAULT 0 | tentativas |
| created_at | TIMESTAMPTZ | recebimento |
| processed_at | TIMESTAMPTZ | conclusão |

---

## 6.3 Índices Obrigatórios

### Resolução de tenant por instância

CREATE UNIQUE INDEX idx_webhook_sources_key
ON webhook_sources(source_key);

CREATE INDEX idx_webhook_sources_tenant
ON webhook_sources(tenant_id);

### Chats e mensagens

CREATE INDEX idx_chats_tenant_phone
ON chats(tenant_id, phone);

CREATE INDEX idx_chats_session
ON chats(session_id);

CREATE INDEX idx_chat_messages_chat
ON chat_messages(chat_id);

CREATE INDEX idx_chat_messages_tenant
ON chat_messages(tenant_id);

CREATE INDEX idx_chat_messages_correlation
ON chat_messages(correlation_id);

### dados_cliente

CREATE INDEX idx_dados_cliente_tenant_phone
ON dados_cliente(tenant_id, telefone);

CREATE INDEX idx_dados_cliente_negocio
ON dados_cliente USING GIN(dados_negocio);

### Configuração JSONB

CREATE INDEX idx_tenants_config
ON tenants USING GIN(config);

### Busca vetorial

CREATE INDEX idx_documents_embedding
ON documents
USING ivfflat (embedding vector_cosine_ops)
WITH (lists = 100);

CREATE INDEX idx_biblioteca_embedding
ON biblioteca_respostas
USING ivfflat (embedding vector_cosine_ops)
WITH (lists = 100);

---

## 6.4 Schema do JSONB de Configuração do Tenant

{
  "schema_version": 2,

  "pipeline": {
    "steps": [
      "welcome",
      "ai_chat",
      "human_handoff"
    ],

    "active_modules": {
      "welcome": true,
      "ai_chat": true,
      "human_handoff": true,
      "payments": false
    }
  },

  "ai": {
    "provider": "openai",
    "model": "gpt-4o",

    "fallback_provider": "anthropic",
    "fallback_model": "claude-sonnet-4-6",

    "system_prompt":
      "Você é um assistente de atendimento da empresa X.",

    "max_tokens": 1024,
    "temperature": 0.7
  },

  "session": {
    "ttl_minutes": 30,
    "max_history_turns": 20,
    "save_summary_on_expiry": false
  },

  "channels": {
    "whatsapp": {
      "enabled": true
    },

    "kommo": {
      "enabled": false
    }
  }
}

### Versionamento do schema JSONB

schema_version é obrigatório.

Toda alteração estrutural incrementa a versão.

#### Adicionar campos opcionais

Definir default no modelo Pydantic.

Retrocompatível automaticamente.

#### Adicionar campos obrigatórios

Executar migração de dados antes do deploy.

### Fonte única de verdade

TenantConfig (Pydantic)
é a única fonte de verdade para a estrutura válida do JSONB.

---

# 7. Design Patterns Aplicados

## 7.1 Adapter Pattern

Normaliza payloads heterogêneos para NormalizedMessage.

Interface:

WebhookAdapter

Método:

normalize(raw_payload)
-> NormalizedMessage

Cada provedor possui implementação isolada e testável.

---

## 7.2 Factory Pattern

PipelineFactory recebe tenant_id.

Busca configuração JSONB.

Instancia o pipeline correto em runtime.

O worker nunca sabe quais módulos estão ativos.

A decisão é baseada nos active_modules do JSONB.

---

## 7.3 Strategy Pattern

### AIProvider

Interface:

generate_response(messages, config)
-> str

Implementações:

- OpenAIProvider
- AnthropicProvider
- GeminiProvider

O pipeline usa a interface, nunca a implementação concreta.

### Fallback automático

Se o provider principal retornar:

- 429
- 500

O worker tenta o fallback_provider.

Backoff exponencial:

- 1s
- 2s
- 4s
- 8s

### StorageRouter

class StorageRouter:

    def get_primary(self, tenant_id):
        # config, histórico, auditoria

    def get_operational(self, tenant_id):
        # mensagens brutas, status

    def get_logs(self):
        # eventos, métricas, analytics

### StorageRouter como ponto único de mudança

Para consolidar tudo em um único banco:

1. Provisionar banco unificado
2. Migrar dados
3. Atualizar strings de conexão
4. Zero alteração no restante do código

---

## 7.4 Chain of Responsibility

WelcomeStep
-> AIStep
-> HumanHandoffStep
-> ...

O pipeline lê os steps ativos do JSONB.

Monta a chain em memória.

Steps não contratados simplesmente não são adicionados.

### Testabilidade da chain dinâmica

Cada Step deve possuir testes unitários independentes.

A montagem da chain deve ser testada com:

- configuração mínima
- configuração máxima
- AI desabilitada
- fallback habilitado
- cenários limite

# 8. Gestão de Contexto Conversacional

## 8.1 Sessão Ativa (Redis)

- session_id é derivado de:

  hash(tenant_id + sender_id + channel)

- O histórico da sessão ativa é armazenado no Redis com TTL configurável por tenant.

- Valor padrão:

  30 minutos de inatividade

- A expiração do TTL encerra a sessão.

- A próxima mensagem inicia uma nova sessão.

- O Redis é apenas o cache de contexto ativo.

- O sistema de verdade continua sendo o PostgreSQL.

---

## 8.2 Persistência (PostgreSQL Principal)

Todas as mensagens:

- entrada
- saída

são gravadas no PostgreSQL principal para:

- auditoria
- análise
- histórico

A tabela chat_messages registra:

- tokens_used
- cost_usd

permitindo:

- cálculo de custo real por tenant
- billing por uso
- modelos de precificação

---

## 8.3 Resumo de Sessão (Opcional)

Configuração:

session.save_summary_on_expiry = true

Quando o TTL expira:

1. Worker gera resumo usando LLM
2. Resumo é salvo na tabela chats
3. Próxima sessão carrega esse resumo como contexto inicial

Objetivo:

Manter continuidade em atendimentos longos sem carregar todo o histórico.

---

# 9. Observabilidade

## 9.1 Correlation ID

Todo request recebe um UUID v4 no gateway.

Fluxo completo:

Gateway (geração)
→ Redis (task)
→ Worker
→ Steps
→ LLM
→ Resposta final

### Regra absoluta

Nenhum log pode ser emitido sem correlation_id.

Qualquer componente que não propague correlation_id é considerado bug.

---

## 9.2 Structured Logging

Todos os logs devem ser JSON.

Schema mínimo:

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

Ferramentas compatíveis:

- Datadog
- Grafana Loki
- AWS CloudWatch
- ELK Stack

---

## 9.3 Monitoramento de Filas Celery

| Métrica | Alerta sugerido |
|----------|----------------|
| Tamanho da fila | > N mensagens por X minutos |
| Taxa de erro | > Y% nas últimas Z horas |
| Latência fim-a-fim | > SLA definido por tenant |
| Falhas consecutivas de LLM | Acionar fallback |
| Cache miss webhook_sources | Indica configuração faltando |

### Ferramentas

Mínimo:

Flower

Produção:

Prometheus + Grafana

---

## 9.4 Setup Operacional do Celery

### Serializer

JSON

Nunca pickle.

Motivo:

Risco de segurança.

### Dead Letter Queue

Tarefas que excedem max_retries:

→ dlq.{task_name}

Nunca são descartadas silenciosamente.

### Retry

autoretry_for

max_retries = 3

retry_backoff = True

### Persistência

Redis com AOF habilitado.

Objetivo:

Não perder tarefas após reinicialização.

### Idempotência

Toda task deve verificar se o message_id já foi processado antes de executar.

---

# 10. Infraestrutura e Free Tiers

## 10.1 Limites Conhecidos

| Serviço | Free Tier | Uso |
|----------|----------|------|
| Neon PostgreSQL | 512 MB | Tenants, config, histórico, auditoria |
| Railway PostgreSQL | 5 GB | Mensagens brutas |
| MongoDB Atlas | 512 MB | Logs e métricas |
| Upstash Redis | 10.000 req/dia | Sessões, broker, cache |
| Fly.io / Railway | ~US$0 até certo uso | API + Workers |
| Cloudflare Workers | 100.000 req/dia | Entrada de webhooks |

---

## 10.2 Estratégia de Escalonamento

O StorageRouter abstrai completamente o banco utilizado.

Quando um free tier atingir limite:

1. Provisionar novo banco
2. Executar migração
3. Atualizar strings de conexão
4. Nenhuma alteração adicional no código

---

# 11. Estrutura de Pastas

Estrutura considerada imutável.

Novos módulos devem ser adicionados dentro dela.

Nunca reestruturar.

project/

├── pyproject.toml
├── .env.example
├── .env
├── docker-compose.yml
├── Dockerfile
├── alembic.ini

├── alembic/
│   ├── env.py
│   └── versions/

├── app/

│   ├── entrypoint/

│   │   ├── __init__.py
│   │   ├── main.py
│   │   ├── dependencies.py

│   │   ├── webhooks/
│   │   │   ├── __init__.py
│   │   │   ├── router.py

│   │   │   ├── adapters/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── base.py
│   │   │   │   ├── evolution.py
│   │   │   │   ├── kommo.py
│   │   │   │   └── registry.py

│   │   │   └── schemas.py

│   │   └── health/
│   │       ├── __init__.py
│   │       └── router.py

│   ├── application/
│   │   ├── __init__.py
│   │   ├── celery.py

│   │   └── tasks/
│   │       ├── __init__.py
│   │       └── process_message.py

│   ├── domain/

│   │   ├── __init__.py

│   │   ├── pipeline/
│   │   │   ├── __init__.py
│   │   │   ├── factory.py
│   │   │   ├── base_step.py

│   │   │   └── steps/
│   │   │       ├── __init__.py
│   │   │       ├── welcome.py
│   │   │       ├── ai_chat.py
│   │   │       └── human_handoff.py

│   │   ├── ai/
│   │   │   ├── __init__.py
│   │   │   ├── base_provider.py
│   │   │   └── schemas.py

│   │   ├── conversation/
│   │   │   ├── __init__.py
│   │   │   ├── session.py
│   │   │   └── schemas.py

│   │   └── tenant/
│   │       ├── __init__.py
│   │       ├── config.py
│   │       └── schemas.py

│   └── infrastructure/

│       ├── __init__.py

│       ├── storage/
│       │   ├── __init__.py
│       │   ├── router.py
│       │   ├── primary.py
│       │   └── operational.py

│       ├── cache/
│       │   ├── __init__.py
│       │   └── redis.py

│       ├── ai_providers/
│       │   ├── __init__.py
│       │   ├── openai.py
│       │   ├── anthropic.py
│       │   └── gemini.py

│       ├── logs/
│       │   ├── __init__.py
│       │   └── mongo.py

│       └── models/
│           ├── __init__.py
│           ├── tenant.py
│           ├── conversation.py
│           └── message_queue.py

└── tests/

    ├── __init__.py
    ├── conftest.py

    ├── unit/

    │   ├── domain/
    │   │   ├── pipeline/
    │   │   ├── ai/
    │   │   └── tenant/

    │   └── entrypoint/
    │       └── adapters/

    └── integration/
        ├── test_webhook_flow.py
        └── test_storage_router.py

---

## 11.1 Regras da Estrutura

- domain/ NUNCA importa de entrypoint/, application/ ou infrastructure/
- entrypoint/ e application/ podem importar domain/
- novos adapters ficam em entrypoint/webhooks/adapters/
- novos steps ficam em domain/pipeline/steps/
- novos providers ficam em infrastructure/ai_providers/
- nenhum arquivo fora de tests/ importa tests/
- models/ é o único local onde tabelas são definidas
- storage/router.py é o único local que conhece os bancos físicos

---

## 11.2 Tabela de Decisão Rápida

| Se você está criando... | Pasta correta |
|-------------------------|---------------|
| Novo endpoint HTTP | app/entrypoint/ |
| Novo adapter webhook | app/entrypoint/webhooks/adapters/ |
| Nova task Celery | app/application/tasks/ |
| Novo step do pipeline | app/domain/pipeline/steps/ |
| Regra de negócio | app/domain/ |
| Novo provedor de LLM | app/infrastructure/ai_providers/ |
| Novo modelo SQLAlchemy | app/infrastructure/models/ |
| Acesso a banco | app/infrastructure/storage/ |
| Cache Redis | app/infrastructure/cache/ |
| Schema externo | app/entrypoint/ |
| Schema interno | app/domain/ |
| Configuração de tenant | app/domain/tenant/schemas.py |
| Teste unitário | tests/unit/ |
| Teste de integração | tests/integration/ |

=== FIM DO DOCUMENTO ===