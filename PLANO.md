# Plano: ERP integrado ao Open Delivery (FastAPI + SQLite)

Especificação alvo: **Open Delivery v1.7.1** (Abrasel), OpenAPI em
https://abrasel-nacional.github.io/opendelivery/openapi.yaml

## 1. Papel do sistema no padrão

O Open Delivery define três papéis:

| Papel | Quem é | O que hospeda |
|---|---|---|
| **Software Service (SS)** | **o nosso ERP** | `GET /v1/merchant`, webhook `POST /v1/newEvent` |
| Ordering Application (OA) | marketplace / app de pedidos | `/oauth/token`, polling, ack, pedidos, status, `menuUpdated`, `merchantOnboarding` |
| Logistics Service (LS) | operador logístico | `/v1/logistics/*` (fora do escopo inicial) |

Logo o ERP **fornece** dados de merchant/catálogo e o webhook de eventos, e **consome** a
API da OA (token, polling, ack, detalhes do pedido, mudanças de status, cancelamento).

Para testar tudo de ponta a ponta sem depender de um marketplace real, o projeto inclui
um **simulador de OA** (`mock_oa`), um app FastAPI separado que implementa o lado da OA.

## 2. Fluxos que serão implementados

### Merchant / catálogo
1. ERP cadastra merchant, serviços (DELIVERY/TAKEOUT/INDOOR), horários, cardápios,
   categorias, itens, ofertas, grupos de opções e disponibilidades (API interna `/erp/...`).
2. ERP monta o `MerchantDescription` e o expõe em **`GET /v1/merchant`**
   (auth por `X-API-KEY` ou Bearer OAuth), com `lastUpdate` e `TTL` (500 a 86400 s).
3. ERP registra/atualiza a URL do merchant na OA: **`PUT {OA}/v1/merchantOnboarding`**.
4. A cada alteração de catálogo o ERP notifica a OA: **`POST {OA}/v1/menuUpdated`**.
5. ERP consulta o resultado do processamento: **`GET {OA}/v1/merchantStatus`**.

### Pedidos: entrada
1. **Webhook**: `POST /v1/newEvent` no ERP. Valida `X-App-Id`, `X-App-MerchantId` e
   `X-App-Signature` (HMAC-SHA256 do corpo bruto com o client secret, hex minúsculo;
   conferir o texto exato da spec antes de fechar). Responde 200 com corpo vazio.
   Webhook não exige ack.
2. **Polling**: worker em background chama `GET {OA}/v1/events:polling` a cada 30 s
   (configurável), com `x-polling-merchants` (até 100 por chamada). Trata 204
   (sem eventos). Até 1000 eventos por resposta.
3. **Ack**: `POST {OA}/v1/events/acknowledgment` em lotes de até 100, só depois de o
   evento ser gravado no banco.
4. **Deduplicação por `eventId`** (chave única), seja qual for a origem (webhook ou polling).
5. Para evento `CREATED` (ou pedido desconhecido) o ERP busca
   `GET {OA}/v1/orders/{orderId}` e grava o pedido completo.

### Pedidos: ciclo de vida (ERP chama a OA)
`confirm` → `preparing`* → `readyForPickup` → `pickedUp`* → `dispatch` → `delivered`*,
mais `validateCode`, `tracking`, `requestCancellation`, `acceptCancellation`,
`denyCancellation`. (* opcionais, enviados conforme as flags `sendPreparing`,
`sendPickedUp`, `sendDelivered`, `sendTracking` do pedido.)

Uma máquina de estados no ERP bloqueia transições inválidas antes de chamar a OA.
422 da OA em ação repetida é tratado como idempotente.

### Pedidos: consulta no ERP
`GET /erp/orders` (filtros: merchant, status, tipo, período, paginação),
`GET /erp/orders/{id}`, `GET /erp/orders/{id}/events`, `GET /erp/events` (pendentes de ack).

## 3. Arquitetura

```
app/
  main.py                 # FastAPI do ERP
  core/                   # config (pydantic-settings), db, logging, segurança (HMAC, API key)
  models/                 # SQLAlchemy 2.0
  schemas/
    opendelivery/         # Pydantic fiel à spec v1.7.1 (Merchant, Order, Event, ...)
    erp/                  # DTOs da API interna
  services/               # regras: catálogo, montagem do merchant, pedidos, máquina de estados
  integrations/oa_client/ # httpx async: token com cache, polling, ack, ações de pedido
  api/
    opendelivery/         # rotas do padrão expostas pelo ERP (/v1/merchant, /v1/newEvent)
    erp/                  # rotas internas (/erp/...)
  workers/                # polling + reenvio de ações com falha (asyncio no lifespan)
mock_oa/                  # simulador da Ordering Application (outro app FastAPI)
tests/                    # pytest + httpx; e2e ERP <-> mock_oa
alembic/
```

Bibliotecas: FastAPI, Pydantic v2, SQLAlchemy 2.0 (async, `aiosqlite`), Alembic,
httpx, pydantic-settings, pytest/pytest-asyncio, respx (mock HTTP), uvicorn.
SQLite em modo WAL para aguentar o worker e a API ao mesmo tempo.

## 4. Modelo de dados (SQLite)

- **integrations**: uma por OA (base_url, app_id, client_id, client_secret, polling ativo).
- **oa_tokens**: access_token, expires_at (cache do client_credentials).
- **merchants**: id (documento + UUID), status, basic_info (colunas + JSON para
  endereço/contatos), ttl, last_update, api_key.
- **merchant_integrations**: merchant × OA (merchant_id externo, onboarding status).
- **services**, **service_hours**, **menus**, **categories**, **items**, **item_offers**,
  **option_groups**, **options**, **availabilities**.
- **orders**: id OA, display_id, merchant, type, timing, status atual, total,
  `raw` (JSON completo do pedido), criado/atualizado.
- **order_items** / **order_payments**: colunas principais para consulta, resto em JSON.
- **events**: event_id (único), order_id, type, source (webhook/polling), payload,
  received_at, processed_at, acked_at.
- **order_actions**: ações enviadas à OA (tipo, payload, status HTTP, tentativas, erro).

Os objetos da spec ficam guardados também em JSON bruto, o que evita perder campos
novos de versões futuras.

## 5. Fases de entrega

| Fase | Conteúdo | Pronto quando |
|---|---|---|
| 0. Fundação | estrutura, config, DB/Alembic, healthcheck, pytest | `pytest` verde, `uvicorn` sobe |
| 1. Schemas OD | modelos Pydantic da spec v1.7.1 + testes com exemplos da spec | exemplos da spec validam |
| 2. Catálogo | CRUD `/erp/...`, montagem do `MerchantDescription`, `GET /v1/merchant` | JSON gerado valida no schema |
| 3. Cliente OA | token com cache, `merchantOnboarding`, `menuUpdated`, `merchantStatus` | testes com respx + mock_oa |
| 4. Entrada de pedidos | webhook com HMAC, worker de polling, ack, dedupe, busca de detalhes | pedido criado no mock_oa aparece no ERP pelas duas vias |
| 5. Ciclo de vida | máquina de estados, ações de status, cancelamento, tracking, reenvio | fluxo completo CREATED → CONCLUDED e cancelamento nos testes e2e |
| 6. Consulta | listagem/filtros, eventos, histórico, OpenAPI documentado | endpoints no `/docs` |
| 7. (opcional) Logística | cliente LS e webhook `newLogisticEvent` | a definir |

## 6. Pontos de atenção na spec

- O texto da spec chama o webhook de pedido de `orderUpdate`, mas o path é
  `/v1/newEvent`. O de cardápio é chamado de `merchantUpdate`, mas o path é
  `/v1/menuUpdated`. Seguiremos os paths.
- O enum `eventType` tem inconsistências (`PREPARATION_REQUESTED`, `CANCELLATION_DENIED`).
  Vamos aceitar valores desconhecidos sem quebrar e gravá-los mesmo assim.
- Credenciais OAuth são por merchant (emitidas pela OA). O modelo de dados prevê isso.

### Decisões da Fase 3 (divergências entre o brief e a spec)

- **Credenciais por vínculo, não por integração.** A spec exige uma credencial OAuth por merchant.
  O brief previa `client_id`/`client_secret` na integração; seguimos a spec. Ficam em
  `merchant_integrations`, e o `client_secret` fica legível no banco (o cliente OAuth precisa dele)
  e nunca sai em respostas da API.
- **`menuUpdated` está em `x-webhooks` na spec**, não em `paths`. Implementamos
  `POST {OA}/v1/menuUpdated` com corpo vazio, que faz a OA reler `GET /v1/merchant`.
- **Cada vínculo merchant × OA tem a própria API key.** O onboarding gera a chave, envia à OA em
  `getMerchantURL.apiKey` e guarda só o hash no vínculo (`merchant_integrations.api_key_hash`).
  `GET /v1/merchant` aceita a chave do merchant ou a de qualquer vínculo. Um onboarding refeito
  troca só a chave daquela OA, e o hash novo só é gravado se a OA aceitar. Uma chave única por
  merchant foi descartada: uma segunda OA invalidava a primeira.
- **Credenciais do mock** são cadastradas por `POST /mock/clientes` (não por variável de ambiente),
  e os tokens e merchants do mock ficam no banco dele.

## 7. Decisões em aberto

1. Incluir o simulador de OA (`mock_oa`)? (recomendado: sim)
2. A API interna `/erp` precisa de autenticação de usuário agora, ou só API key?
3. Logística entra no escopo?
4. Haverá frontend, ou só API por enquanto?
