# SCHEMA DE BANCO DE DADOS
## Modelagem Multi-Tenant
**1.0**

### 1. Decisoes de Migracao

| O que mudou e por que |
| :--- |
| **MANTIDO:** nomes de tabelas em português (chats, dados_cliente, chat_messages) — consistência com o legado |
| **MANTIDO:** campos de negócio como phone, lead_id, contact_id, etapa_followup |
| **MANTIDO:** tabelas biblioteca_respostas e documents com suporte a embeddings (pgvector) |
| **ALTERADO:** campos específicos de negócio por cliente (barco_anterior, possui_barco, objetivos/dores, estagio, funil, porte_barco, etc.) migrados para JSONB em `dados_cliente.dados_negocio` |
| *Motivo:* cada tenant tem campos proprios — colunas fixas inviabilizam a plataforma multi-tenant |
| **ALTERADO:** configuracoes_sistema substituida por tabela tenants + JSONB de configuracao |
| *Motivo:* a tabela original era chave/valor plano sem isolamento por tenant |
| **ADICIONADO:** tabela tenants (nucleo do modelo multi-tenant) |
| **ADICIONADO:** tabela webhook_sources (resolucao de instancia para tenant) |
| **ADICIONADO:** campos de observabilidade (correlation_id, tokens_used, cost_usd, latency_ms) |
| **ADICIONADO:** schema_version no JSONB para controle de migracoes futuras |

---

### 2. PostgreSQL Principal
Armazena: tenants, configuracao JSONB, histórico de conversas.

#### 2.1 tenants
Núcleo do modelo multi-tenant. Cada cliente da plataforma e um registro nessa tabela.

| Coluna | Tipo | Nullable | Descrição |
| :--- | :--- | :--- | :--- |
| `id` | UUID | NOT NULL PK | Identificador único do tenant. UUID v4. |
| `name` | TEXT | NOT NULL | Nome comercial do cliente/empresa. |
| `config` | JSONB | NOT NULL | Configuração completa do pipeline, módulos ativos, parâmetros de IA e sessão. Ver schema JSONB na seção 5. |
| `schema_version` | INTEGER | NOT NULL DEFAULT 1 | Versão do schema do JSONB. Incrementado a cada mudança estrutural. Permite migrações condicionais. |
| `is_active` | BOOLEAN | NOT NULL DEFAULT true | Flag de ativação do tenant. Desativar aqui suspende todo o processamento sem deletar dados. |
| `created_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | Data de criação do registro. |
| `updated_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | Data da última atualização. Atualizado via trigger. |

#### 2.2 webhook_sources
Mapeia identificadores de instancia dos provedores para tenants. Permite que múltiplos clientes usem o mesmo servidor Evolution API em instancias separadas.

| Coluna | Tipo | Nullable | Descricao |
| :--- | :--- | :--- | :--- |
| `id` | UUID | NOT NULL PK | Identificador unico. |
| `source_key` | TEXT | NOT NULL UNIQUE | Identificador da instancia no provedor. Ex: instanceName da Evolution, account_id do Kommo. |
| `tenant_id` | UUID | NOT NULL FK | Referência para tenants.id. |
| `provider` | TEXT | NOT NULL | Nome do provedor: evolution, kommo, telegram etc. |
| `is_active` | BOOLEAN | NOT NULL DEFAULT true | Desabilitar aqui para de receber mensagens desta instancia sem remover o registro. |
| `created_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | Data de criação. |

#### 2.3 chats
Representa uma sessão de conversa. Adaptada para multi-tenant com adição de tenant_id e correlation_id.

| Coluna | Tipo | Nullable | Descrição |
| :--- | :--- | :--- | :--- |
| `Id` | BIGSERIAL | NOT NULL PK | Identificador numérico sequencial. Mantido do legado para compatibilidade. |
| `tenant_id` | UUID | NOT NULL FK | Referência para tenants.id. Isola conversas por cliente da plataforma. |
| `phone` | TEXT | NOT NULL | Número de telefone do lead. Mantido do legado. |
| `channel` | TEXT | NOT NULL DEFAULT 'whatsapp' | Canal de origem: whatsapp, kommo, telegram etc. |
| `session_id` | TEXT | NOT NULL | Hash derivado de (tenant_id + phone + channel). Usado para recuperar sessão no Redis. |
| `correlation_id` | UUID | YES | ID de rastreabilidade da última mensagem processada nesta conversa. |
| `etapa_followup` | NUMERIC | YES | Etapa atual do fluxo de follow-up. Mantido do legado. |
| `atendimento_manual` | BOOLEAN | YES DEFAULT false | Flag de transbordo para atendimento humano. |
| `cliente_respondeu` | TIMESTAMPTZ | YES | Timestamp da última resposta do lead. Alterado de DATE para TIMESTAMPTZ para precisão. |
| `created_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | Data de criação da conversa. |
| `updated_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | Data da última atualização. Atualizado via trigger. |

#### 2.4 chat_messages
Histórico completo de todas as mensagens. Enriquecida com campos de observabilidade (tokens, custo, latência para medição de custos a por cliente e outras métricas).

| Coluna | Tipo | Nullable | Descrição |
| :--- | :--- | :--- | :--- |
| `id` | BIGSERIAL | NOT NULL PK | Identificador numérico sequencial. Mantido do legado. |
| `chat_id` | BIGINT | NOT NULL FK | Referência para chats.id. |
| `tenant_id` | UUID | NOT NULL FK | Desnormalizado de chats para facilitar queries de analytics por tenant sem join. |
| `correlation_id` | UUID | YES | ID de rastreabilidade. Permite recuperar toda a cadeia de logs de uma mensagem específica. |
| `lead_id` | TEXT | YES | ID do lead no CRM externo (Kommo etc.). Mantido do legado. |
| `phone` | TEXT | NOT NULL | Número de telefone. Mantido do legado. |
| `user_message` | TEXT | YES | Mensagem enviada pelo lead. Mantido do legado. |
| `bot_message` | TEXT | YES | Resposta gerada pelo sistema. Mantido do legado. |
| `message_type` | TEXT | YES | Tipo da mensagem: text, audio, image, document, button_reply. |
| `active` | BOOLEAN | YES DEFAULT true | Flag de mensagem ativa. Mantido do legado. |
| `ai_provider` | TEXT | YES | Provedor de LLM que gerou a resposta: openai, anthropic, gemini. |
| `tokens_used` | INTEGER | YES | Total de tokens consumidos nesta interação. |
| `cost_usd` | NUMERIC(10,6) | YES | Custo em USD desta interacao. Permite billing por uso. |
| `latency_ms` | INTEGER | YES | Latencia em milissegundos da geracao da resposta. |
| `created_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | Timestamp da mensagem. |

#### 2.5 dados_cliente
Perfil do lead. Campos universais permanecem como colunas. Campos especificos de negocio por tenant migrados para o JSONB dados_negocio — a principal mudanca em relacao ao legado.

| Coluna | Tipo | Nullable | Descricao |
| :--- | :--- | :--- | :--- |
| `id` | BIGSERIAL | NOT NULL PK | Identificador numerico sequencial. Mantido do legado. |
| `tenant_id` | UUID | NOT NULL FK | Referencia para tenants.id. |
| `telefone` | TEXT | NOT NULL | Telefone do lead. Mantido do legado. INDEX recomendado. |
| `nomewpp` | TEXT | YES | Nome exibido no WhatsApp. Mantido do legado. |
| `como_chamar` | TEXT | YES | Preferencia de tratamento do lead. Mantido do legado. |
| `lead_id` | TEXT | YES | ID do lead no CRM externo. Mantido do legado. |
| `contact_id` | TEXT | YES | ID de contato no CRM externo. Mantido do legado. |
| `atendimento_ia` | BOOLEAN | NOT NULL DEFAULT true | Flag de uso de IA no atendimento. Mantido do legado. |
| `atendimento` | TEXT | YES | Descricao do tipo de atendimento. Mantido do legado. |
| `venda_perdida` | BOOLEAN | YES DEFAULT false | Flag de venda perdida. Mantido do legado. |
| `motivo_perda` | TEXT | YES | Motivo da perda. Mantido do legado. |
| `tem_duplicata_kommo` | BOOLEAN | YES DEFAULT false | Flag de duplicata no Kommo. Mantido do legado. |
| `dados_negocio` | JSONB | YES | Campos especificos do negocio do tenant: estagio, funil, objetivos, dados de produto (barco, etc.), localizacao e qualquer outro campo custom. Substituiu as colunas fixas do legado. |
| `created_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | Data de criacao. Renomeado de created_at original. |
| `updated_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | Data de atualizacao. Alterado de DATE para TIMESTAMPTZ. |

| Campos migrados para dados_negocio JSONB |
| :--- |
| Os seguintes campos do legado foram absorvidos pelo JSONB dados_negocio: |
| objetivos/dores, localizacao, barco_anterior, estagio, possui_barco, |
| barco_falando, funil, porte_barco, aberto_apresentacao |
| Exemplo de dados_negocio para um tenant de vendas de barcos: |
| `{ "estagio": "qualificado", "funil": "vendas", "possui_barco": "sim",` |
| `  "barco_anterior": "Focker 19", "porte_barco": "medio",` |
| `  "objetivos": "uso em familia", "localizacao": "SP", "aberto_apresentacao": true }` |
| Para um tenant diferente (ex: clinica), o JSONB teria campos completamente distintos, sem alterar a estrutura da tabela. |

---

### 3. PostgreSQL Operacional
Armazena mensagens brutas recebidas e status de processamento. Volume alto, sem necessidade de joins com o banco principal. Provedor: Railway (free tier: 5 GB).

#### 3.1 message_queue
Registra cada webhook recebido antes do processamento. Permite rastreabilidade completa e reprocessamento em caso de falha.

| Coluna | Tipo | Nullable | Descricao |
| :--- | :--- | :--- | :--- |
| `id` | UUID | NOT NULL PK | Identificador unico. UUID v4. |
| `correlation_id` | UUID | NOT NULL | Correlation ID gerado no gateway. Vincula este registro a todos os logs da mesma mensagem. |
| `tenant_id` | UUID | NOT NULL | ID do tenant resolvido pelo Adapter. Nao FK pois este banco nao tem a tabela tenants. |
| `provider` | TEXT | NOT NULL | Provedor de origem: evolution, kommo, etc. |
| `message_id` | TEXT | NOT NULL | ID unico da mensagem no provedor de origem. Usado para deduplicacao. |
| `raw_payload` | JSONB | NOT NULL | Payload original completo recebido do webhook. Preservado integralmente para auditoria e reprocessamento. |
| `normalized_payload` | JSONB | YES | NormalizedMessage resultante apos processamento do Adapter. Null se o processamento falhou. |
| `status` | TEXT | NOT NULL DEFAULT 'pending' | Status: pending, processing, completed, failed, deduplicated. |
| `error_message` | TEXT | YES | Mensagem de erro em caso de status = failed. |
| `retry_count` | INTEGER | NOT NULL DEFAULT 0 | Numero de tentativas de processamento realizadas. |
| `created_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | Timestamp de recebimento do webhook. |
| `processed_at` | TIMESTAMPTZ | YES | Timestamp de conclusao do processamento. |

---

### 4. Tabelas de Embeddings (pgvector)
Mantidas no mesmo banco principal ou em instancia Supabase (que tem suporte nativo a pgvector). Estrutura preservada do legado com pequenos ajustes.

#### 4.1 documents
Documentos base para RAG (Retrieval Augmented Generation). Estrutura do legado mantida.

| Coluna | Tipo | Nullable | Descricao |
| :--- | :--- | :--- | :--- |
| `id` | BIGSERIAL | NOT NULL PK | Mantido do legado. |
| `tenant_id` | UUID | NOT NULL FK | Adicionado para isolamento multi-tenant de documentos. |
| `content` | TEXT | YES | Conteudo textual do documento. Mantido do legado. |
| `metadata` | JSONB | YES | Metadados do documento: fonte, data, categoria, etc. Mantido do legado. |
| `embedding` | VECTOR(1536) | YES | Vetor de embedding gerado pelo modelo de embeddings. Tipo vector requer extensao pgvector. |
| `created_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | Data de criacao. |

#### 4.2 biblioteca_respostas
Biblioteca de respostas pre-aprovadas para busca semantica. Estrutura do legado mantida.

| Coluna | Tipo | Nullable | Descricao |
| :--- | :--- | :--- | :--- |
| `id` | BIGSERIAL | NOT NULL PK | Mantido do legado. |
| `tenant_id` | UUID | NOT NULL FK | Adicionado para isolamento multi-tenant. |
| `content` | TEXT | YES | Texto da resposta. Mantido do legado. |
| `metadata` | JSONB | YES | Metadados: categoria, tags, contexto de uso. Mantido do legado. |
| `embedding` | VECTOR(1536) | YES | Vetor de embedding para busca semantica por similaridade. |
| `is_active` | BOOLEAN | NOT NULL DEFAULT true | Flag para desativar respostas sem remover da biblioteca. |
| `created_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | Data de criacao. |

---

### 5. Schema do JSONB de Configuracao do Tenant
Estrutura de referencia do campo config na tabela tenants. Todo campo opcional deve ter default no modelo Pydantic correspondente (TenantConfig).

```json
{
  "schema_version": 2,
  "pipeline": {
    "steps": ["welcome", "ai_chat", "human_handoff"],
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
    "fallback_model": "claude-3-5-sonnet-20241022",
    "system_prompt": "Voce e um assistente de atendimento da empresa X.",
    "max_tokens": 1024,
    "temperature": 0.7
  },
  "session": {
    "ttl_minutes": 30,
    "max_history_turns": 20,
    "save_summary_on_expiry": false
  },
  "channels": {
    "whatsapp": { "enabled": true },
    "kommo": { "enabled": false }
  }
}
```
### 6. DDL Completo — PostgreSQL Principal

```sql
CREATE EXTENSION IF NOT EXISTS 'pgcrypto';
CREATE EXTENSION IF NOT EXISTS 'vector';

-- tenants
CREATE TABLE tenants (
    id           UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    name         TEXT        NOT NULL,
    config       JSONB       NOT NULL DEFAULT '{}',
    schema_version INTEGER   NOT NULL DEFAULT 1,
    is_active    BOOLEAN     NOT NULL DEFAULT true,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- webhook_sources
CREATE TABLE webhook_sources (
    id           UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    source_key   TEXT        NOT NULL UNIQUE,
    tenant_id    UUID        NOT NULL REFERENCES tenants(id),
    provider     TEXT        NOT NULL,
    is_active    BOOLEAN     NOT NULL DEFAULT true,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- chats
CREATE TABLE chats (
    id                BIGSERIAL   PRIMARY KEY,
    tenant_id         UUID        NOT NULL REFERENCES tenants(id),
    phone             TEXT        NOT NULL,
    channel           TEXT        NOT NULL DEFAULT 'whatsapp',
    session_id        TEXT        NOT NULL,
    correlation_id    UUID,
    etapa_followup    NUMERIC,
    atendimento_manual BOOLEAN    DEFAULT false,
    cliente_respondeu TIMESTAMPTZ,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- chat_messages
CREATE TABLE chat_messages (
    id             BIGSERIAL    PRIMARY KEY,
    chat_id        BIGINT       NOT NULL REFERENCES chats(id),
    tenant_id      UUID         NOT NULL REFERENCES tenants(id),
    correlation_id UUID,
    lead_id        TEXT,
    phone          TEXT         NOT NULL,
    user_message   TEXT,
    bot_message    TEXT,
    message_type   TEXT,
    active         BOOLEAN      DEFAULT true,
    ai_provider    TEXT,
    tokens_used    INTEGER,
    cost_usd       NUMERIC(10,6),
    latency_ms     INTEGER,
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT now()
);

-- dados_cliente
CREATE TABLE dados_cliente (
    id                  BIGSERIAL    PRIMARY KEY,
    tenant_id           UUID         NOT NULL REFERENCES tenants(id),
    telefone            TEXT         NOT NULL,
    nomewpp             TEXT,
    como_chamar         TEXT,
    lead_id             TEXT,
    contact_id          TEXT,
    atendimento_ia      BOOLEAN      NOT NULL DEFAULT true,
    atendimento         TEXT,
    venda_perdida       BOOLEAN      DEFAULT false,
    motivo_perda        TEXT,
    tem_duplicata_kommo BOOLEAN      DEFAULT false,
    dados_negocio       JSONB        DEFAULT '{}',
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ  NOT NULL DEFAULT now()
);

-- documents (pgvector)
CREATE TABLE documents (
    id         BIGSERIAL    PRIMARY KEY,
    tenant_id  UUID         NOT NULL REFERENCES tenants(id),
    content    TEXT,
    metadata   JSONB,
    embedding  VECTOR(1536),
    created_at TIMESTAMPTZ  NOT NULL DEFAULT now()
);

-- biblioteca_respostas
CREATE TABLE biblioteca_respostas (
    id         BIGSERIAL    PRIMARY KEY,
    tenant_id  UUID         NOT NULL REFERENCES tenants(id),
    content    TEXT,
    metadata   JSONB,
    embedding  VECTOR(1536),
    is_active  BOOLEAN      NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ  NOT NULL DEFAULT now()
);

-- indices
CREATE INDEX idx_webhook_sources_tenant ON webhook_sources(tenant_id);
CREATE INDEX idx_chats_tenant_phone ON chats(tenant_id, phone);
CREATE INDEX idx_chats_session ON chats(session_id);
CREATE INDEX idx_chat_messages_chat ON chat_messages(chat_id);
CREATE INDEX idx_chat_messages_tenant ON chat_messages(tenant_id);
CREATE INDEX idx_chat_messages_correlation ON chat_messages(correlation_id);
CREATE INDEX idx_dados_cliente_tenant_phone ON dados_cliente(tenant_id, telefone);
CREATE INDEX idx_dados_cliente_negocio ON dados_cliente USING GIN(dados_negocio);
CREATE INDEX idx_tenants_config ON tenants USING GIN(config);
CREATE INDEX idx_documents_tenant ON documents(tenant_id);
CREATE INDEX idx_biblioteca_tenant ON biblioteca_respostas(tenant_id);

-- indices de busca vetorial (IVFFlat para performance)
CREATE INDEX idx_documents_embedding ON documents
USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);
CREATE INDEX idx_biblioteca_embedding ON biblioteca_respostas
USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);

-- trigger de updated_at
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN NEW.updated_at = now(); RETURN NEW; END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_tenants_updated_at
BEFORE UPDATE ON tenants
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_chats_updated_at
BEFORE UPDATE ON chats
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_dados_cliente_updated_at
BEFORE UPDATE ON dados_cliente
FOR EACH ROW EXECUTE FUNCTION set_updated_at();
```