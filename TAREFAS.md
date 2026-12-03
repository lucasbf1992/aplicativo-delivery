# Tarefas

Detalhamento do [PLANO.md](PLANO.md). Cada tarefa é pequena o bastante para um commit.
As dependências estão entre colchetes.

## Fase 0: Fundação
- [x] **T0.1** Projeto com `uv` (`pyproject.toml`), dependências e ferramentas de lint (ruff)
- [x] **T0.2** Estrutura de pastas `app/`, `mock_oa/`, `tests/`
- [x] **T0.3** Configuração via `pydantic-settings` (`.env`, `.env.example`) [T0.1]
- [x] **T0.4** Banco: engine async SQLAlchemy + aiosqlite, WAL, sessão por request, `Base` [T0.3]
- [x] **T0.5** Alembic configurado para async, migração inicial [T0.4]
- [x] **T0.6** App ERP com lifespan e `GET /health` [T0.4]
- [x] **T0.7** App mock OA com `GET /health`, banco próprio [T0.4]
- [x] **T0.8** pytest + pytest-asyncio, fixture de banco em memória e cliente httpx [T0.6, T0.7]
- [x] **T0.9** README com como rodar os dois apps e os testes; git init
- [x] **T0.10** Seed de restaurante fictício no formato Open Delivery (`seed/restaurante_exemplo.json`, gerado por `scripts/gerar_seed.py`)

## Fase 1: Schemas Open Delivery (v1.7.1)
- [x] **T1.1** Baixar o `openapi.yaml` para `docs/spec/` (referência fixa da versão)
- [x] **T1.2** Tipos comuns: `Price`, `Address`, `Image`, `ContactPhone`, enums (aceitando valores desconhecidos) [T1.1]
- [x] **T1.3** Schemas de merchant: `MerchantDescription`, `BasicInfo`, `Service`, `ServiceHours`, `Menu`, `Category`, `Item`, `ItemOffer`, `OptionGroup`, `Option`, `Availability` [T1.2]
- [x] **T1.4** Schemas de pedido: `Order`, `OrderItem`, `Payments`, `Customer`, `Delivery`, `Takeout`, `Indoor`, `Discounts`, `OtherFees` [T1.2]
- [x] **T1.5** Schemas de evento e ações: `Event`, `AckEvents`, `CancellationRequest`, `Tracking`, `MerchantUpdate`, `TokenResponse` [T1.2]
- [x] **T1.6** Testes validando os exemplos da própria spec e o seed [T1.3–T1.5]

## Fase 2: Catálogo e `GET /v1/merchant`
- [x] **T2.1** Models: `merchants`, `services`, `service_hours` + migração
- [x] **T2.2** Models: `menus`, `categories`, `items`, `item_offers`, `option_groups`, `options`, `availabilities` + migração
- [x] **T2.3** CRUD `/erp/merchants` (incluindo geração de `api_key`) [T2.1]
- [x] **T2.4** CRUD `/erp/merchants/{id}/services` e horários [T2.1]
- [x] **T2.5** CRUD de cardápio: menus, categorias, itens, ofertas, opções, disponibilidades [T2.2]
- [x] **T2.6** Serviço que monta o `MerchantDescription` a partir do banco; `lastUpdate` muda a cada alteração [T1.3, T2.3–T2.5]
- [x] **T2.7** `GET /v1/merchant` com auth por `X-API-KEY` ou Bearer [T2.6]
- [x] **T2.8** Testes: JSON gerado valida no schema da spec [T2.7]
- [x] **T2.9** Importação de merchant no formato Open Delivery: serviço idempotente (upsert por ID), CLI `scripts/importar_merchant.py <arquivo.json>` e rota `POST /erp/merchants/import` [T1.3, T2.1, T2.2]
- [x] **T2.10** Teste de ida e volta: importar o seed e conferir que `GET /v1/merchant` devolve o mesmo conteúdo [T2.7, T2.9]

## Fase 3: Cliente da OA e integração de merchant
- [ ] **T3.1** Models: `integrations`, `merchant_integrations`, `oa_tokens` + CRUD `/erp/integrations`
- [ ] **T3.2** Cliente httpx da OA com token `client_credentials` em cache e renovação [T1.5, T3.1]
- [ ] **T3.3** Mock OA: `POST /oauth/token` emitindo credenciais de teste [T0.7]
- [ ] **T3.4** `PUT merchantOnboarding` (ERP → OA) + endpoint no mock [T3.2]
- [ ] **T3.5** `POST menuUpdated` disparado ao alterar catálogo + endpoint no mock (que relê `GET /v1/merchant`) [T2.6, T3.2]
- [ ] **T3.6** `GET merchantStatus` + endpoint no mock [T3.2]
- [ ] **T3.7** Testes com respx e e2e com mock OA [T3.3–T3.6]

## Fase 4: Entrada de pedidos
- [ ] **T4.1** Models: `orders`, `order_items`, `order_payments`, `events` (`event_id` único) + migração
- [ ] **T4.2** Mock OA: criar pedido de teste (`POST /mock/orders`), fila de eventos, `GET /v1/orders/{id}` [T3.3]
- [ ] **T4.3** Mock OA: `GET /v1/events:polling` (204 quando vazio, `x-polling-merchants`) e `POST /v1/events/acknowledgment` [T4.2]
- [ ] **T4.4** Mock OA: envio de webhook `newEvent` assinado com HMAC [T4.2]
- [ ] **T4.5** Serviço de ingestão de eventos: dedupe por `eventId`, busca de detalhes do pedido, gravação [T4.1, T3.2]
- [ ] **T4.6** `POST /v1/newEvent` no ERP: valida `X-App-Id`, `X-App-MerchantId`, `X-App-Signature` [T4.5]
- [ ] **T4.7** Worker de polling: intervalo configurável, lotes de 100 merchants, ack em lotes de 100 após gravar [T4.5]
- [ ] **T4.8** Testes e2e: pedido criado no mock chega ao ERP via webhook e via polling, sem duplicar [T4.3–T4.7]

## Fase 5: Ciclo de vida do pedido
- [ ] **T5.1** Máquina de estados do pedido (transições válidas por tipo DELIVERY/TAKEOUT/INDOOR)
- [ ] **T5.2** Model `order_actions` (log de chamadas à OA, tentativas, erro) [T4.1]
- [ ] **T5.3** Ações ERP → OA: `confirm`, `preparing`, `readyForPickup`, `pickedUp`, `dispatch`, `delivered` respeitando as flags `send*` [T5.1, T5.2]
- [ ] **T5.4** `validateCode` e `tracking` [T5.3]
- [ ] **T5.5** Cancelamento: `requestCancellation`, `acceptCancellation`, `denyCancellation` (iniciado por qualquer lado) [T5.3]
- [ ] **T5.6** Endpoints no mock OA para todas as ações, gerando os eventos correspondentes [T4.2]
- [ ] **T5.7** Rotas `/erp/orders/{id}/<ação>`; 422 de ação repetida tratado como idempotente [T5.3–T5.5]
- [ ] **T5.8** Worker de reenvio de ações com falha (backoff) [T5.2]
- [ ] **T5.9** Testes e2e: CREATED → CONCLUDED por tipo de pedido, e cancelamento pelos dois lados [T5.6–T5.8]

## Fase 6: Consulta
- [ ] **T6.1** `GET /erp/orders` com filtros (merchant, status, tipo, período) e paginação
- [ ] **T6.2** `GET /erp/orders/{id}` e `GET /erp/orders/{id}/events`
- [ ] **T6.3** `GET /erp/events` (filtro por pendentes de ack/processamento)
- [ ] **T6.4** Revisão da documentação OpenAPI (`/docs`), tags e exemplos

## Fase 7 (opcional): Logística
- [ ] **T7.1** Definir escopo (ERP como cliente de LS? webhook `newLogisticEvent`?)
