# ERP Open Delivery

ERP no papel de **Software Service** do padrão [Open Delivery](https://abrasel-nacional.github.io/opendelivery/) v1.7.1,
com FastAPI e SQLite. Inclui um simulador de **Ordering Application** (`mock_oa/`) para testes de ponta a ponta.

- Plano: [PLANO.md](PLANO.md)
- Tarefas: [TAREFAS.md](TAREFAS.md)

## Requisitos

- Python 3.14
- [uv](https://docs.astral.sh/uv/)

## Instalação

```bash
uv sync
cp .env.example .env
uv run alembic upgrade head
```

## Rodando

ERP (porta 8000, docs em http://localhost:8000/docs):

```bash
uv run uvicorn app.main:app --reload --port 8000
```

Simulador de Ordering Application (porta 8001):

```bash
uv run uvicorn mock_oa.main:app --reload --port 8001
```

## Testes e lint

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

## Seed

`seed/restaurante_exemplo.json` é um restaurante fictício (Cantina Bella Massa: 4 categorias,
12 produtos, 4 grupos de opções, delivery e retirada) no formato `Merchant` do Open Delivery,
o mesmo que `GET /v1/merchant` devolve. Para regenerar:

```bash
uv run python scripts/gerar_seed.py
```

## Importar o seed (merchant no banco)

Com o banco migrado (`uv run alembic upgrade head`), importe o seed:

```bash
uv run python scripts/importar_merchant.py seed/restaurante_exemplo.json
```

A primeira execução cria o merchant e imprime uma **API key**; ela não é mostrada de novo (o banco
guarda só o hash). A importação é idempotente: rodar de novo atualiza o mesmo merchant pelo ID,
sem duplicar nada. Objetos que saíram do arquivo são removidos, e o `lastUpdate` é o do arquivo.
A mesma importação está na rota `POST /erp/merchants/import` (corpo: o JSON `Merchant`).

Com o ERP no ar, o cardápio sai assim (use a API key):

```bash
curl -H "X-API-KEY: <chave>" http://localhost:8000/v1/merchant
# ou: curl -H "Authorization: Bearer <chave>" http://localhost:8000/v1/merchant
```

A chave identifica o merchant: `GET /v1/merchant` não recebe ID na URL. Para trocar a chave,
`POST /erp/merchants/{id}/api-key`; a anterior deixa de funcionar na hora.

## CRUD do ERP (`/erp`)

- `/erp/merchants`: cadastrar (gera a API key), listar, ler, `PUT` e apagar.
- `/erp/merchants/{id}/services`, `/menus`, `/categories`, `/items`, `/item-offers`,
  `/option-groups` (as opções vão dentro do grupo), `/availabilities`: listar, criar, ler,
  `PUT` e apagar. Os horários de um serviço vêm no campo `serviceHours` do próprio serviço.

Toda alteração valida o merchant inteiro (schema `Merchant` da spec e referências entre objetos,
por exemplo, oferta com item inexistente é recusada com 422) e atualiza `lastUpdate`.

Acesso: toda rota `/erp` exige `Authorization: Bearer <ERP_ADMIN_TOKEN>` (401 sem token ou com
token errado; 503 se `ERP_ADMIN_TOKEN` não estiver configurado). `/v1/*` (a OA) não muda: usa a
API key do merchant e o webhook assinado.

## Interface de testes (`/admin`)

Uso só da equipe de testes, no navegador. Tudo em `/admin` exige login.

- **Entrar:** `http://localhost:8000/admin` (sem login, vai para `/admin/login`). Usuário e senha
  são os de `ADMIN_USUARIO` e `ADMIN_SENHA_HASH`. A sessão dura 8 h e fica no cookie `HttpOnly`
  (`SameSite=Lax`). Sair: botão **Sair**.
- **Gerar o hash da senha:** `uv run python scripts/gerar_hash_admin.py`. Ele pede a senha (pelo
  menos 12 caracteres, sem eco) e imprime `ADMIN_SENHA_HASH=scrypt$...`. Copie a linha para o `.env`.
  A senha em texto não é guardada em lugar nenhum.
  O hash tem `$`: se você carregar o `.env` pelo shell (`source .env`), ponha o valor entre aspas
  simples, senão o shell expande os `$`. O próprio app lê o `.env` sem problema.
- **Atrás de proxy com TLS:** a verificação de origem compara `scheme://Host`. Se o proxy não
  repassar o `Host` e o esquema originais, todo POST do `/admin` responde 403 (falha fechada, não é
  brecha). O cookie de sessão também não tem `Secure`; ponha o atributo no proxy se precisar.
- **Sem configuração, o acesso não abre:** se faltar `ADMIN_USUARIO`, `ADMIN_SENHA_HASH` ou
  `ERP_ADMIN_TOKEN`, `/admin` e `/erp` respondem 503 dizendo o que falta. Não há usuário ou senha padrão.
- **Pedidos (`/admin/pedidos`):** lista com filtros de status, tipo e restaurante, atualizada a
  cada 5 s. Clique num pedido para ver dados, itens e eventos. Os botões de ação só aparecem quando
  a máquina de estados permite; se a OA recusar, o motivo dela aparece na tela.
  Uma transição inválida na tela responde 200 com o motivo em alerta, sem chamar a OA (a API
  responde 422 para o mesmo caso); é o comportamento aceito.
- **Início (`/admin`):** pedidos de hoje por status (dia em UTC), vínculos com erro e eventos
  pendentes de ack.
- **Restaurantes (`/admin/restaurantes`):** lista e cadastro (nome, documento, endereço, latitude e
  longitude). Importar um JSON Open Delivery por textarea ou arquivo mostra os erros de validação.
  Cada restaurante tem abas: **Dados** (nome, status), **Serviços** (DELIVERY, TAKEOUT, INDOOR, com
  horários; DELIVERY pede o raio de entrega em metros, e a área é um círculo centrado no endereço do
  restaurante, como a spec 1.7.1 exige; polígono não é criado pela tela), **Cardápio** e **Integrações**. Apagar pede confirmação na própria tela e mostra
  quantos pedidos e eventos somem junto (o banco apaga em cascata). Não há recusa: quem confirma
  leva os pedidos junto.
- **API key:** gerar ou trocar mostra a chave uma única vez. O banco guarda só o hash; depois disso
  a tela nunca mostra a chave.
- **Cardápio:** menus, categorias, itens (preço e imagem por URL), ofertas (com serviço),
  grupos de opções com opções, e disponibilidades. Campos obrigatórios são checados antes de gravar.
- **Integrações (`/admin/integracoes`):** cadastro das OAs (nome, URL, app_id, polling). Em um
  restaurante, **Vincular** pede `client_id` e `client_secret`; o vínculo faz o onboarding
  automaticamente. O secret é gravado e nunca volta à tela. **Desvincular** abre uma confirmação
  que mostra quantos pedidos e eventos do vínculo serão apagados; só a confirmação apaga.
  Na aba, os botões **Refazer onboarding**,
  **Avisar cardápio** e **Ver status** falam com a OA; vínculos com falha aparecem destacados.
- Cancelamento de pedido não está nesta versão.

Variáveis (ver `.env.example`, valores de exemplo que devem ser trocados):

| Variável | Para quê |
|---|---|
| `ADMIN_USUARIO` | usuário do `/admin` |
| `ADMIN_SENHA_HASH` | hash scrypt da senha (gerado pelo script) |
| `ERP_ADMIN_TOKEN` | token do `/erp` (`Authorization: Bearer`) |

Nenhum desses valores deve ir para o Git.

## Integração com a OA (Ordering Application)

O ERP conversa com uma OA em três momentos: onboarding (`PUT /v1/merchantOnboarding`), aviso de
cardápio (`POST /v1/menuUpdated`) e status (`GET /v1/merchantStatus`). O simulador `mock_oa/` faz
o papel da OA para testes e desenvolvimento.

Rodar o ERP e o simulador (portas de exemplo; o ERP precisa saber a própria URL pública, que vai
para a OA no onboarding):

```bash
ERP_PUBLIC_BASE_URL=http://localhost:8000 uv run uvicorn app.main:app --port 8000
uv run uvicorn mock_oa.main:app --port 8001
```

Cadastrar a integração e vincular um merchant (a OA emite a credencial por merchant):

```bash
# 1) Cadastrar a credencial no simulador (em uma OA real, quem faz isso é a OA)
curl -X POST http://localhost:8001/mock/clientes -H 'content-type: application/json' \
  -d '{"client_id":"cli-1","client_secret":"sec-1","merchant_id":"<id do merchant>"}'

# 2) Cadastrar a OA no ERP
curl -X POST http://localhost:8000/erp/integrations -H 'content-type: application/json' \
  -d '{"nome":"OA de teste","base_url":"http://localhost:8001","app_id":"app-1"}'

# 3) Vincular o merchant: faz o onboarding e devolve o estado
curl -X POST http://localhost:8000/erp/merchants/<id>/integrations -H 'content-type: application/json' \
  -d '{"integration_id":"<id da integração>","client_id":"cli-1","client_secret":"sec-1"}'
```

Depois disso, cada alteração de cardápio ou de merchant avisa a OA em segundo plano. A OA relê
`GET /v1/merchant`. Falha da OA não desfaz a gravação: o resultado fica no vínculo
(`GET /erp/merchants/<id>/integrations/<vinculo>`, campos `onboarding` e `cardapio`). Para tentar
de novo: `POST .../onboarding` ou `POST .../cardapio`. Para ver o processamento na OA:
`GET .../status` (502 se a OA não responder).

Rotas: `/erp/integrations` (CRUD), `/erp/merchants/{id}/integrations` (vincular, listar, ler,
desvincular, refazer onboarding, avisar cardápio, status). O `client_secret` nunca é devolvido.

Sem fila: falhas de aviso não são reenviadas sozinhas (fica para a Fase 4/5, junto com o worker).

## Rodar ERP + OA real (pedido de ponta a ponta)

Usa a Ordering Application (https://github.com/lucasbf1992/order-application-open-delivery) em vez do simulador. Portas: ERP 8001, OA 8101 (não use 8000 nem 8100 se elas estiverem em uso).

1. OA, em outra pasta (clone da OA): `uv sync` e, na pasta da OA,
   `OA_PORT=8101 OA_PUBLIC_BASE_URL=http://127.0.0.1:8101 OA_WEBHOOK_URL=http://127.0.0.1:8001/v1/newEvent uv run python -m app`.
   A credencial padrão da OA (`hub-local` / `hub-local-secret`) aceita só chamadas desta máquina.
2. ERP: `ERP_PUBLIC_BASE_URL=http://127.0.0.1:8001 uv run uvicorn app.main:app --port 8001`
   (com `ERP_POLLING_INTERVAL_SECONDS=3` o polling é mais rápido nos testes).
3. Cadastre a OA, importe o seed e vincule o merchant (o onboarding é automático):
   - `POST /erp/integrations` com `{"nome":"OA local","base_url":"http://127.0.0.1:8101","app_id":"<app_id da OA>","polling_ativo":true}`;
   - `POST /erp/merchants/{id}/integrations` com `{"integration_id":"...","client_id":"hub-local","client_secret":"hub-local-secret"}`.
   O `app_id` é o `X-App-Id` que o `make merchant` da OA mostra ao criar a loja.
4. Na pasta da OA: `OA_PORT=8101 MERCHANT=<id> make pedido` cria um pedido. Ele chega ao ERP por webhook (`POST /v1/newEvent`) ou por polling, sem duplicar.
5. Ações pelo ERP: `POST /erp/orders/{id}/confirm`, `readyForPickup`, `dispatch`, `delivered` (e `preparing`, `pickedUp`). Se a OA recusar, o ERP responde 422 com o motivo dela. Na OA, `OA_PORT=8101 PEDIDO=<id> make concluir` gera o CONCLUDED.

Cancelamento pelos dois lados: `POST /erp/orders/{id}/requestCancellation` (corpo: `reason`, `code`, `mode`), `acceptCancellation` e `denyCancellation` (corpo: `reason`, `code`). Na OA: `OA_PORT=8101 MERCHANT=<id> MODO=handshake make cancelar PEDIDO=<id>` (o app pede) e `make aceitar-cancelamento PEDIDO=<id>` (o app aceita o pedido do ERP).

Ação com a OA fora do ar fica guardada e é reenviada com espera de 60 s, 120 s, ... (até 5 tentativas); a API responde 202. Intervalo do reenvio: `ERP_REENVIO_INTERVALO_SECONDS` (padrão 15).

`tracking` (`POST /erp/orders/{id}/tracking`, só com `sendTracking`) e `validateCode` (`POST /erp/orders/{id}/validateCode?deliveryCode=...`, só DELIVERY) seguem a spec 1.7.1. A OA real ainda não tem essas rotas; use a OA simulada (`mock_oa`) para testá-las.

Consulta: `GET /erp/orders` (filtros `merchant_id`, `status`, `tipo`, `de`, `ate`; paginação `limit` e `offset`), `GET /erp/orders/{id}/events` e `GET /erp/events?pendentes=true`. Detalhes na documentação em `/docs`.

## Migrações

```bash
uv run alembic revision --autogenerate -m "descricao"
uv run alembic upgrade head
```
