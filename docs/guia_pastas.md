# GUIA DE RESPONSABILIDADES
## Estrutura de Pastas — Regras Imutaveis de Arquitetura
**Versao 1.0 — Junho 2025**

### Principio Central
Cada pasta tem uma responsabilidade unica e nao pode executar o que pertence a outra. A violacao desse principio nao e um estilo ruim — e um bug de arquitetura que compromete testabilidade, escalabilidade e manutenibilidade do projeto. A regra de dependencia e unidirecional e inviolavel:

| Regra de dependencia | Permissão / Restrição |
| :--- | :--- |
| **entrypoint** | pode importar de: application, domain, infrastructure |
| **application** | pode importar de: domain, infrastructure |
| **domain** | nao importa de NENHUMA outra camada do projeto |
| **infrastructure** | pode importar de: domain (somente schemas/interfaces) |
| **Atenção** | Se domain importar de FastAPI, Celery ou SQLAlchemy: bug de arquitetura. |

---

### 1. Raiz do Projeto

| Arquivo / Pasta | Responsabilidade | Regra |
| :--- | :--- | :--- |
| `pyproject.toml` | Dependencias, versoes, configuracao de ferramentas (pytest, ruff, mypy) | Nao referenciar modulos internos do projeto |
| `.env.example` | Template de variaveis de ambiente com valores ficticios. Commitado no repositorio | Nunca conter valores reais. Apenas chaves e exemplos |
| `.env` | Variaveis de ambiente reais. NUNCA commitado no repositorio | Deve estar no .gitignore |
| `docker-compose.yml` | Orquestra containers locais: FastAPI, Celery worker, Redis, PostgreSQL para desenvolvimento | Nao usar em producao diretamente |
| `Dockerfile` | Imagem de producao do servidor Python | Unica imagem — tanto API quanto workers rodam a partir dela com comandos diferentes |
| `alembic.ini` | Configuracao do Alembic para migrations de banco de dados | Aponta para app/infrastructure/models/ |
| `alembic/` | Pasta gerenciada pelo Alembic. Contem env.py e versoes de migration | Nao editar migrations geradas manualmente salvo em casos excepcionais documentados |

---

### 2. app/entrypoint/
Porta de entrada do sistema. E a unica camada que conversa diretamente com o mundo externo (HTTP, webhooks). Nao contem logica de negocio — apenas recebe, valida, e delega.

| O que NUNCA deve existir aqui |
| :--- |
| - Regras de negocio (ex: 'se o cliente nao tem modulo ativo, faca X') |
| - Chamadas diretas a banco de dados fora do ciclo request/response de saude |
| - Processamento de mensagens ou logica de IA |
| - Imports de domain/pipeline/, domain/ai/ ou domain/conversation/ |

| Arquivo | Responsabilidade |
| :--- | :--- |
| `main.py` | Instancia a aplicacao FastAPI. Registra todos os routers. Configura middlewares (CORS, logging, tratamento de excecoes globais). Ponto de entrada do servidor. |
| `dependencies.py` | Funcoes de injecao de dependencia do FastAPI (Depends). Fornece instancias de StorageRouter, clientes Redis, e outras dependencias compartilhadas para os routers via DI. |
| `webhooks/router.py` | Define os endpoints HTTP: POST /webhooks/evolution, POST /webhooks/kommo, POST /webhooks/{provider}. Chama o AdapterRegistry, realiza deduplicacao e enfileira a tarefa. |
| `webhooks/schemas.py` | Modelos Pydantic de entrada dos webhooks (payloads brutos de cada provedor) e o schema NormalizedMessage que sai dos Adapters. |
| `webhooks/adapters/base.py` | Interface abstrata WebhookAdapter com o metodo normalize(raw_payload) -> NormalizedMessage. Todos os Adapters herdam daqui. |
| `webhooks/adapters/evolution.py` | Adapter concreto para Evolution API. Sabe interpretar o payload especifico da Evolution e converter para NormalizedMessage. |
| `webhooks/adapters/kommo.py` | Adapter concreto para Kommo CRM. Sabe interpretar o payload do Kommo e converter para NormalizedMessage. |
| `webhooks/adapters/registry.py` | Mapeia o nome do provedor (string da URL) para a classe Adapter correspondente. Adicionar novo provedor = registrar aqui e criar o arquivo do Adapter. |
| `health/router.py` | Endpoint GET /health para health checks de infraestrutura (load balancer, monitoramento). |

---

### 3. app/application/
Camada de orquestracao assincrona. Os workers Celery vivem aqui. Essa camada conhece o fluxo de execucao, mas nao conhece as regras de negocio — ela apenas chama o dominio na ordem correta e trata falhas.

| O que NUNCA deve existir aqui |
| :--- |
| - Logica de negocio (ex: montar prompts, decidir etapa do atendimento) |
| - Chamadas diretas a APIs de LLM |
| - Parsing de payloads de webhook |
| - Definicao de rotas HTTP |

| Arquivo | Responsabilidade |
| :--- | :--- |
| `celery.py` | Instancia e configura o objeto Celery: broker URL, backend, serializer JSON, filas, politicas de retry e configuracao do Dead Letter Queue. Unico lugar onde a configuracao do Celery existe. |
| `tasks/process_message.py` | Task principal do Celery. Recebe a NormalizedMessage da fila, busca a configuracao do tenant via StorageRouter, instancia o PipelineFactory, executa a chain de steps e persiste o resultado. Gerencia retry com backoff exponencial. |

---

### 4. app/domain/
Nucleo do sistema. Contem toda a logica de negocio. Nao tem nenhuma dependencia de framework externo — nenhum import de FastAPI, Celery, SQLAlchemy ou Redis. E completamente testavel com pytest puro, sem necessidade de subir banco ou fila.

| Regra absoluta do dominio |
| :--- |
| Se um arquivo dentro de domain/ tiver qualquer um dos imports abaixo, e um bug de arquitetura: |
| `from fastapi import ...` |
| `from celery import ...` |
| `from sqlalchemy import ...` |
| `from redis import ...` |
| O dominio pode importar apenas: stdlib Python, Pydantic, e outros modulos dentro de domain/ |

| Arquivo | Responsabilidade |
| :--- | :--- |
| `pipeline/factory.py` | PipelineFactory: recebe o tenant_id e o JSONB de configuracao do tenant. Instancia os Steps ativos na ordem definida pelo JSONB e retorna a chain pronta para execucao. |
| `pipeline/base_step.py` | Classe abstrata BaseStep com o metodo execute(context) -> context. Todo Step herda daqui. Define a interface da chain e garante que todos os steps sejam intercambiaveis. |
| `pipeline/steps/welcome.py` | Step de boas-vindas. Logica de primeira mensagem, identificacao do lead e coleta inicial de dados. Ativo apenas para tenants com o modulo welcome habilitado no JSONB. |
| `pipeline/steps/ai_chat.py` | Step de atendimento por IA. Chama a interface AIProvider (nao implementacao concreta), monta o contexto conversacional e gera a resposta. Ativo apenas para tenants com modulo ai_chat habilitado. |
| `pipeline/steps/human_handoff.py` | Step de transbordo para atendimento humano. Logica de deteccao de necessidade de transbordo e notificacao. Ativo apenas para tenants com o modulo habilitado. |
| `ai/base_provider.py` | Interface abstrata AIProvider com metodo generate_response(messages, config) -> str. Isola o dominio de qualquer SDK de LLM especifico. |
| `ai/schemas.py` | Schemas Pydantic internos: AIRequest, AIResponse, Message. Usados pelo dominio para comunicar com os providers sem acoplar a contratos externos. |
| `conversation/session.py` | Logica de gestao de sessao conversacional: criacao, recuperacao e encerramento de sessoes. Define quando uma sessao expira e como o historico e gerenciado. |
| `conversation/schemas.py` | Schemas de conversa: Message, Conversation, SessionContext. Representam o estado da conversa em memoria durante o processamento. |
| `tenant/config.py` | TenantConfig: le e valida o JSONB de configuracao do tenant. Define os valores default para campos opcionais, garantindo retrocompatibilidade com schema_versions anteriores. |
| `tenant/schemas.py` | Modelos Pydantic completos do JSONB de configuracao do tenant, incluindo pipeline, modulos ativos, configuracao de IA e parametros de sessao. |

---

### 5. app/infrastructure/
Implementacoes concretas de tudo que e externo ao dominio: bancos de dados, cache, APIs de terceiros, sistemas de log. O dominio define interfaces; a infraestrutura as implementa.

| O que NUNCA deve existir aqui |
| :--- |
| - Logica de negocio de qualquer tipo |
| - Regras de atendimento, montagem de prompts ou decisoes de fluxo |
| - Definicao de interfaces (estas ficam em domain/) |

| Arquivo | Responsabilidade |
| :--- | :--- |
| `storage/router.py` | StorageRouter: implementa o Strategy Pattern por tipo de operacao. Metodos get_primary(tenant_id), get_operational(tenant_id) e get_logs() retornam a conexao correta. Unico lugar no codigo que sabe qual banco fisico armazena cada tipo de dado. |
| `storage/primary.py` | Gerencia a connection pool async com o PostgreSQL principal (Neon/Supabase). Armazena: tenants, configuracao JSONB, historico de conversas, auditoria. |
| `storage/operational.py` | Gerencia a connection pool async com o PostgreSQL operacional (Railway). Armazena: mensagens brutas recebidas, NormalizedMessage, status de processamento. |
| `cache/redis.py` | Cliente Redis (Upstash). Responsavel por: sessoes conversacionais com TTL, deduplicacao de mensagens, cache de configuracao de tenant e mapeamento webhook_sources. |
| `ai_providers/openai.py` | OpenAIProvider: implementa AIProvider para OpenAI. Gerencia autenticacao, formatacao de mensagens no padrao OpenAI, retry com backoff e tratamento de erros de rate limit. |
| `ai_providers/anthropic.py` | AnthropicProvider: implementa AIProvider para Anthropic. Mesma interface, adaptada para o SDK e convencoes da Anthropic. |
| `ai_providers/gemini.py` | GeminiProvider: implementa AIProvider para Google Gemini. Mesma interface, adaptada para o SDK do Google. |
| `logs/mongo.py` | Cliente MongoDB Atlas ou Firestore. Responsavel por gravar logs estruturados, eventos de sistema, metricas de uso e dados de analytics. |
| `models/tenant.py` | SQLAlchemy ORM models: tabelas tenants e webhook_sources. Unico lugar onde a estrutura dessas tabelas e definida em codigo. |
| `models/conversation.py` | SQLAlchemy ORM models: tabelas chats e chat_messages. Historico e contexto das conversas. |
| `models/message_queue.py` | SQLAlchemy ORM model para mensagens brutas recebidas no banco operacional. Rastreia status de processamento de cada mensagem. |

---

### 6. tests/
Suite de testes. A separacao em unit/ e integration/ reflete a separacao arquitetural: testes unitarios nao tocam banco, fila ou APIs externas — testam logica pura com mocks. Testes de integracao testam o fluxo completo com dependencias reais (banco de teste, Redis de teste).

| Arquivo / Pasta | Responsabilidade |
| :--- | :--- |
| `conftest.py` | Fixtures globais compartilhadas: cliente de banco de teste, instancia Redis de teste, factories de objetos de dominio, fixtures de JSONB de configuracao representando diferentes perfis de tenant (minimo, maximo, casos-limite). |
| `unit/domain/pipeline/` | Testes de cada Step isolado. Nenhum banco, nenhuma fila. Input: contexto mockado. Assert: contexto de saida. Um arquivo de teste por Step. |
| `unit/domain/ai/` | Testes da logica de AIProvider com mock do SDK. Testa formatacao de mensagens, tratamento de erros, logica de fallback. |
| `unit/domain/tenant/` | Testes de validacao do JSONB via TenantConfig. Casos: JSONB valido, campos ausentes, schema_version antiga, modulos desabilitados. |
| `unit/entrypoint/adapters/` | Testes de cada WebhookAdapter com fixtures de payloads reais capturados de Evolution API e Kommo. Assert: NormalizedMessage resultante com campos corretos. |
| `integration/test_webhook_flow.py` | Fluxo completo: POST no endpoint de webhook, verificacao de enfileiramento no Redis, execucao da task pelo worker, verificacao de persistencia no banco. Usa banco e Redis de teste reais. |
| `integration/test_storage_router.py` | Verifica que o StorageRouter roteia cada tipo de operacao para o banco correto e que a troca de banco (simulando consolidacao) funciona alterando apenas o router. |

---

### 7. Tabela de Decisao Rapida
Use esta tabela ao criar qualquer novo arquivo para determinar onde ele deve estar.

| Se voce esta criando... | Pasta correta |
| :--- | :--- |
| Um novo endpoint HTTP | `app/entrypoint/` |
| Um Adapter para novo provedor de webhook | `app/entrypoint/webhooks/adapters/` |
| Uma nova task Celery | `app/application/tasks/` |
| Um novo Step do pipeline de atendimento | `app/domain/pipeline/steps/` |
| Uma regra de negocio ou decisao de fluxo | `app/domain/` |
| Um novo provedor de LLM | `app/infrastructure/ai_providers/` |
| Um novo modelo SQLAlchemy (tabela) | `app/infrastructure/models/` |
| Logica de acesso a banco de dados | `app/infrastructure/storage/` |
| Logica de cache ou sessao Redis | `app/infrastructure/cache/` |
| Um schema Pydantic de contrato externo | `app/entrypoint/` (entrada) ou `app/domain/` (interno) |
| Um schema Pydantic de configuracao de tenant | `app/domain/tenant/schemas.py` |
| Teste de logica pura sem dependencias | `tests/unit/` |
| Teste de fluxo completo com banco real | `tests/integration/` |

---
---