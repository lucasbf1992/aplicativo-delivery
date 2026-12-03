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

**Pendente:** as rotas `/erp` não têm autenticação. A Fase 2 não definiu quem pode usá-las; até
definir, não exponha o ERP fora da máquina de desenvolvimento.

## Migrações

```bash
uv run alembic revision --autogenerate -m "descricao"
uv run alembic upgrade head
```
