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
- [x] **T3.1** Models: `integrations`, `merchant_integrations`, `oa_tokens` + CRUD `/erp/integrations`
- [x] **T3.2** Cliente httpx da OA com token `client_credentials` em cache e renovação [T1.5, T3.1]
- [x] **T3.3** Mock OA: `POST /oauth/token` emitindo credenciais de teste [T0.7]
- [x] **T3.4** `PUT merchantOnboarding` (ERP → OA) + endpoint no mock [T3.2]
- [x] **T3.5** `POST menuUpdated` disparado ao alterar catálogo + endpoint no mock (que relê `GET /v1/merchant`) [T2.6, T3.2]
- [x] **T3.6** `GET merchantStatus` + endpoint no mock [T3.2]
- [x] **T3.7** Testes com respx e e2e com mock OA [T3.3–T3.6]

## Fase 4: Entrada de pedidos
- [x] **T4.1** Models: `orders`, `order_items`, `order_payments`, `events` (`event_id` único) + migração
- [-] **T4.2** Mock OA: criar pedido de teste (`POST /mock/orders`), fila de eventos, `GET /v1/orders/{id}` [T3.3] — substituído pela OA real (clone da OA, não o mock)
- [-] **T4.3** Mock OA: `GET /v1/events:polling` (204 quando vazio, `x-polling-merchants`) e `POST /v1/events/acknowledgment` [T4.2] — substituído pela OA real (polling e ack contra a OA)
- [-] **T4.4** Mock OA: envio de webhook `newEvent` assinado com HMAC [T4.2] — substituído pela OA real (webhook assinado enviado pela OA)
- [x] **T4.5** Serviço de ingestão de eventos: dedupe por `eventId`, busca de detalhes do pedido, gravação [T4.1, T3.2]
- [x] **T4.6** `POST /v1/newEvent` no ERP: valida `X-App-Id`, `X-App-MerchantId`, `X-App-Signature` [T4.5]
- [x] **T4.7** Worker de polling: intervalo configurável, lotes de 100 merchants, ack em lotes de 100 após gravar [T4.5]
- [x] **T4.8** Testes e2e: pedido criado no mock chega ao ERP via webhook e via polling, sem duplicar [T4.3–T4.7] — feito como roteiro + verificação contra a OA real (duas lojas), não como teste automatizado

## Fase 5: Ciclo de vida do pedido
- [x] **T5.1** Máquina de estados do pedido (transições válidas por tipo DELIVERY/TAKEOUT/INDOOR) — `app/services/maquina_pedido.py` (espelha a regra da OA), antes de chamar a OA
- [x] **T5.2** Model `order_actions` (log de chamadas à OA, tentativas, erro) [T4.1] — `order_actions` (migração b1d2e3f4a5c6), com estado, tentativas, status HTTP e erro
- [x] **T5.3** Ações ERP → OA: `confirm`, `preparing`, `readyForPickup`, `pickedUp`, `dispatch`, `delivered` respeitando as flags `send*` [T5.1, T5.2] — confirm, preparing (sendPreparing), readyForPickup, dispatch (só DELIVERY), pickedUp (sendPickedUp), delivered (sendDelivered); verificado contra a OA real
- [~] **T5.4** `validateCode` e `tracking` [T5.3] — tracking e validateCode implementados conforme a spec 1.7.1, testados com a OA simulada; a OA real ainda não tem essas rotas
- [x] **T5.5** Cancelamento: `requestCancellation`, `acceptCancellation`, `denyCancellation` (iniciado por qualquer lado) [T5.3] — requestCancellation, acceptCancellation e denyCancellation pelos dois lados, verificado contra a OA real
- [ ] **T5.6** Endpoints no mock OA para todas as ações, gerando os eventos correspondentes [T4.2]
- [x] **T5.7** Rotas `/erp/orders/{id}/<ação>`; 422 de ação repetida tratado como idempotente [T5.3–T5.5] — rotas /erp/orders/{id}/<ação>; ação repetida é idempotente (204, sem chamar a OA)
- [x] **T5.8** Worker de reenvio de ações com falha (backoff) [T5.2] — worker com backoff (60 s, 120 s, ...), até 5 tentativas; verificado com a OA fora do ar e volta
- [~] **T5.9** Testes e2e: CREATED → CONCLUDED por tipo de pedido, e cancelamento pelos dois lados [T5.6–T5.8] — CONCLUDED por DELIVERY e TAKEOUT e cancelamento pelos dois lados, contra a OA real; tracking e validateCode sem a OA real

## Fase 6: Consulta
- [x] **T6.1** `GET /erp/orders` com filtros (merchant, status, tipo, período) e paginação — filtros por loja, status, tipo e período; paginação com total
- [x] **T6.2** `GET /erp/orders/{id}` e `GET /erp/orders/{id}/events` — GET /erp/orders/{id} e GET /erp/orders/{id}/events
- [x] **T6.3** `GET /erp/events` (filtro por pendentes de ack/processamento) — GET /erp/events, com pendentes=true (eventos de polling sem ack)
- [~] **T6.4** Revisão da documentação OpenAPI (`/docs`), tags e exemplos — tags descritas e resumos nas rotas; faltam exemplos de resposta

## Fase 7 (opcional): Logística — CANCELADA (não haverá)
- [-] **T7.1** Definir escopo (ERP como cliente de LS? webhook `newLogisticEvent`?)

## Fase 8: Interface de testes (`/admin`)

Decisões (respostas do dono):
- Uso só para testes, pela equipe de desenvolvimento. Sem preocupação com tablet ou uso de restaurante.
- Stack: páginas do próprio FastAPI com Jinja2 + HTMX (HTMX vendorizado em `app/web/static/`, sem CDN, sem Node).
- Editor de cardápio com formulários entra no MVP.
- Cancelamento fica fora desta fase.
- Autenticação: login de usuário e senha para `/admin` (cookie de sessão). `/erp` passa a exigir token admin (`Authorization: Bearer`, variável `ERP_ADMIN_TOKEN`). `/v1/*` **não** muda: a OA usa a API key do merchant, e proteger esse caminho quebraria o protocolo.
- As telas chamam os serviços em `app/services/`, não a API por HTTP.

Papéis (tag `[papel]` em cada tarefa, para escolher o agente):
- `auth`: segurança, configuração, dependências de acesso.
- `web`: rotas, templates Jinja2, HTMX, layout.
- `dominio`: serviços e schemas em `app/services/` e `app/schemas/`, quando a tela precisar de algo que ainda não existe.
- `teste`: testes de tela e de acesso.
- `docs`: README, `.env.example`, este arquivo.

Ordem: a fundação (8.1 a 8.6) vem antes de tudo. Depois, cada faixa (pedidos, restaurantes,
cardápio, integrações, início) pode andar em paralelo, cada uma com o seu agente. Dependência
entre faixas só onde está escrita nos colchetes.

### Fundação e autenticação
- [ ] **T8.1** `[auth]` Configuração: `ADMIN_USUARIO`, `ADMIN_SENHA_HASH` e `ERP_ADMIN_TOKEN` em `app/core/config.py`, com valores de exemplo em `.env.example`. Senha guardada como hash (scrypt da biblioteca padrão, sem dependência nova). Script para gerar o hash.
- [ ] **T8.2** `[auth]` Dependência `exigir_admin` aplicada a todas as rotas `/erp/*` (401 sem token ou com token errado). Atualizar os testes de `/erp` que hoje chamam sem autenticação. [T8.1]
- [ ] **T8.3** `[auth]` Login e logout em `/admin/login` e `/admin/logout`: cookie `HttpOnly`, `SameSite=Lax`, expiração; redireciona para o login quando não logado. [T8.1]
- [ ] **T8.4** `[web]` Dependências do projeto: `jinja2` e `python-multipart` (para formulários); HTMX vendorizado em `app/web/static/htmx.min.js`. [T8.1]
- [ ] **T8.5** `[web]` Esqueleto: pacote `app/web/` com `templates/base.html` (layout, menu, mensagens de erro e sucesso), montado em `app/main.py` com `/admin` e arquivos estáticos. [T8.3, T8.4]
- [ ] **T8.6** `[web]` Componentes reutilizáveis de template: tabela, campo de formulário com erro, botão de ação, aviso de erro vindo da API. Sem lógica de negócio nos templates. [T8.5]

### Pedidos
- [ ] **T8.7** `[web]` Lista de pedidos em `/admin/pedidos`, com colunas de status, tipo, restaurante e criação. Usa `GET /erp/orders`. [T8.5]
- [ ] **T8.8** `[dominio]` Filtros da lista (status, tipo, restaurante). Pode ser o T6.1 já existente, se for feito antes. [T6.1]
- [ ] **T8.9** `[web]` Detalhe do pedido em `/admin/pedidos/{id}`: dados, itens, eventos. [T8.7]
- [ ] **T8.10** `[web]` Botões de ação no detalhe (`confirm`, `preparing`, `readyForPickup`, `pickedUp`, `dispatch`, `delivered`), só os permitidos pela máquina de estados. Mostra o motivo quando a OA recusa (422). [T8.9, T5.7]
- [ ] **T8.11** `[web]` Atualização da lista com HTMX (`hx-trigger` a cada 5 s) para acompanhar pedidos criados pelo `make pedido`. [T8.7]

### Restaurantes
- [ ] **T8.12** `[web]` Lista de restaurantes em `/admin/restaurantes` e formulário de cadastro (nome e campos básicos). [T8.5]
- [ ] **T8.13** `[web]` Detalhe do restaurante com abas: dados, serviços, cardápio, integrações. Cada aba é um fragmento HTMX. [T8.12]
- [ ] **T8.14** `[web]` API key: gerar ou trocar, mostrando a chave uma única vez (o banco guarda só o hash). [T8.13]
- [ ] **T8.15** `[web]` Serviços e horários: formulário de cada serviço (DELIVERY, TAKEOUT, INDOOR) e dos horários. [T8.13]
- [ ] **T8.16** `[web]` Importar JSON do formato Open Delivery (textarea ou envio de arquivo), mostrando os erros de validação. Usa `importar_merchant`. [T8.13]
- [ ] **T8.17** `[web]` Apagar restaurante, com confirmação na própria tela (sem `confirm()` do navegador). [T8.13]

### Cardápio (formulários)
Cada tarefa abaixo tem o mesmo padrão: lista, criar, editar, apagar, com validação pelo serviço
de catálogo (`catalogo.py`), que já checa referências entre objetos.
- [ ] **T8.18** `[web]` Menus (`/admin/restaurantes/{id}/cardapio`): lista e formulários. [T8.13]
- [ ] **T8.19** `[web]` Categorias dentro de um menu. [T8.18]
- [ ] **T8.20** `[web]` Itens dentro de uma categoria (nome, descrição, preço, imagem por URL). [T8.19]
- [ ] **T8.21** `[web]` Ofertas do item (`item-offers`), com a opção de escolher o serviço. [T8.20]
- [ ] **T8.22** `[web]` Grupos de opções e opções, aninhados no item. [T8.20]
- [ ] **T8.23** `[web]` Disponibilidades (`availabilities`) do item. [T8.20]

### Integrações (OAs)
- [ ] **T8.24** `[web]` Lista e formulários das OAs em `/admin/integracoes` (nome, URL, app_id, polling ativo). [T8.5]
- [ ] **T8.25** `[web]` Vincular restaurante a uma OA, com `client_id` e `client_secret` no formulário (o secret não volta na tela). [T8.24, T8.13]
- [ ] **T8.26** `[web]` No vínculo: botões de refazer onboarding, avisar cardápio e ver status da OA. Vínculos com falha aparecem destacados. [T8.25]

### Início
- [ ] **T8.27** `[web]` Painel em `/admin`: pedidos de hoje por status, vínculos com erro e eventos pendentes de ack. [T8.7, T8.26]

### Testes e documentação
- [ ] **T8.28** `[teste]` Testes de acesso: toda rota de `/admin` e `/erp` redireciona ou responde 401 sem login. [T8.2, T8.3]
- [ ] **T8.29** `[teste]` Teste de fumaça por faixa: cada página responde 200 logado e o formulário principal grava no banco. Um arquivo de teste por faixa. [cada faixa]
- [ ] **T8.30** `[docs]` README: como entrar em `/admin`, como gerar o hash da senha, variáveis novas. [T8.1, T8.27]
