# PROGRESS.md — Registro de Progresso

---

## Sessão 2026-06-24 — Implementação Completa (Fases 0–6)

### O que foi implementado

#### Fase 0 — Configuração do Projeto
- ✅ `pyproject.toml` — dependências completas (FastAPI, Celery, SQLAlchemy async, Redis, LLM SDKs, dev tools)
- ✅ `.env.example` — template com todas as variáveis
- ✅ `docker-compose.yml` — 5 services: api, worker, postgres-primary, postgres-operational, redis
- ✅ `Dockerfile` — Python 3.12 slim para API e workers
- ✅ `alembic.ini` — configuração padrão
- ✅ `alembic/env.py` — setup async com auto-discovery de modelos
- ✅ `.gitignore` — atualizado para Python, IDE, .env

#### Fase 1 — Fundação (Infrastructure)
- ✅ `app/infrastructure/models/__init__.py` — Base SQLAlchemy + registro de modelos
- ✅ `app/infrastructure/models/tenant.py` — Tenant + WebhookSource ORM
- ✅ `app/infrastructure/models/conversation.py` — Chat, ChatMessage, DadosCliente, Document, BibliotecaResposta
- ✅ `app/infrastructure/models/message_queue.py` — MessageQueue (OperationalBase separada)
- ✅ `app/infrastructure/storage/primary.py` — async engine + session factory
- ✅ `app/infrastructure/storage/operational.py` — async engine + session factory
- ✅ `app/infrastructure/storage/router.py` — StorageRouter (Strategy Pattern)
- ✅ `app/infrastructure/cache/redis.py` — RedisClient (dedup, sessão, webhook cache)
- ✅ `app/domain/tenant/schemas.py` — TenantConfigSchema Pydantic
- ✅ `app/domain/tenant/config.py` — TenantConfig wrapper

#### Fase 2 — Entrada (Entrypoint)
- ✅ `app/entrypoint/webhooks/schemas.py` — NormalizedMessage, ChannelEnum, ContentTypeEnum
- ✅ `app/entrypoint/webhooks/adapters/base.py` — WebhookAdapter ABC
- ✅ `app/entrypoint/webhooks/adapters/evolution.py` — EvolutionAdapter
- ✅ `app/entrypoint/webhooks/adapters/kommo.py` — KommoAdapter (form-encoded)
- ✅ `app/entrypoint/webhooks/adapters/registry.py` — AdapterRegistry
- ✅ `app/entrypoint/webhooks/router.py` — webhook endpoint com fluxo completo
- ✅ `app/entrypoint/health/router.py` — health check
- ✅ `app/entrypoint/dependencies.py` — DI providers
- ✅ `app/entrypoint/main.py` — FastAPI app com lifespan, CORS, exception handler

#### Fase 3 — Domínio
- ✅ `app/domain/ai/base_provider.py` — AIProvider ABC
- ✅ `app/domain/ai/schemas.py` — AIMessage, AIRequest, AIResponse, AIProviderError
- ✅ `app/domain/conversation/schemas.py` — Message, SessionContext
- ✅ `app/domain/conversation/session.py` — SessionManager
- ✅ `app/domain/pipeline/base_step.py` — BaseStep ABC + PipelineContext
- ✅ `app/domain/pipeline/steps/welcome.py` — WelcomeStep
- ✅ `app/domain/pipeline/steps/ai_chat.py` — AIChatStep
- ✅ `app/domain/pipeline/steps/human_handoff.py` — HumanHandoffStep
- ✅ `app/domain/pipeline/factory.py` — PipelineFactory

#### Fase 4 — Workers
- ✅ `app/application/celery.py` — Celery config (JSON serializer, DLQ, retry)
- ✅ `app/application/tasks/process_message.py` — task principal com fluxo completo

#### Fase 5 — Provedores de LLM
- ✅ `app/infrastructure/ai_providers/openai.py` — OpenAIProvider
- ✅ `app/infrastructure/ai_providers/anthropic.py` — AnthropicProvider
- ✅ `app/infrastructure/ai_providers/gemini.py` — GeminiProvider

#### Fase 6 — Testes
- ✅ `tests/conftest.py` — fixtures globais (payloads reais, configs)
- ✅ `tests/unit/entrypoint/adapters/test_adapters.py` — testes Evolution e Kommo
- ✅ `tests/unit/domain/tenant/test_tenant_config.py` — testes TenantConfig
- ✅ `tests/unit/domain/pipeline/test_pipeline.py` — testes Steps e Factory

#### Infraestrutura Adicional
- ✅ `app/infrastructure/logs/mongo.py` — MongoDB client (stub com fallback structlog)

#### Documentação
- ✅ `docs/DECISIONS.md` — 6 decisões técnicas registradas
- ✅ `docs/PROGRESS.md` — este arquivo

### O que está funcional

- Toda a estrutura de código está implementada e segue fielmente a arquitetura documentada
- Regra de camadas respeitada: `domain/` não importa frameworks externos
- StorageRouter abstrai acesso aos bancos corretamente
- Adapters normalizam payloads reais da Evolution API e Kommo CRM
- Pipeline dinâmico monta chain baseada no JSONB do tenant
- Testes unitários cobrem adapters, tenant config e pipeline steps
- Deduplicação, cache de tenant e sessão via Redis implementados
- Provedores de LLM (OpenAI, Anthropic, Gemini) implementados com tracking de custo

### O que está parcialmente implementado

- **MongoDB**: stub pronto, funciona com fallback para structlog. Implementação completa quando Atlas for provisionado.
- **Alembic migrations**: env.py configurado, mas nenhuma migration gerada ainda (requer banco real rodando)
- **Integração LLM no pipeline**: os providers estão implementados mas a injeção do ai_provider no PipelineContext acontece na task `process_message.py` — faltando wiring para selecionar o provider baseado no tenant config

### Problemas conhecidos

1. **Injeção de AIProvider**: A task `process_message.py` não injeta o AIProvider no PipelineContext ainda. O AIChatStep verifica `ai_provider is None` e levanta StepError. Próximo passo é implementar o wiring de provider selection.

2. **Resposta ao canal**: Após o pipeline gerar a resposta, falta implementar o envio de volta ao canal (Evolution API send message, Kommo API reply). Isso será um módulo em `infrastructure/`.

### Próximos passos recomendados

1. **Gerar migrations Alembic** — rodar `docker-compose up postgres-primary` e `alembic revision --autogenerate`
2. **Implementar provider selection** — factory que seleciona OpenAI/Anthropic/Gemini baseado no tenant config e injeta no PipelineContext
3. **Implementar envio de resposta ao canal** — módulos em `infrastructure/` para Evolution API e Kommo API
4. **Testes de integração** — test_webhook_flow.py e test_storage_router.py com banco e Redis reais
5. **DDL do banco operacional** — script para criar tabelas no PostgreSQL Railway
6. **Validação de imports do domain** — script CI que verifica que `domain/` não importa frameworks
