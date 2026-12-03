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

A importação no banco entra na tarefa T2.9.

## Migrações

```bash
uv run alembic revision --autogenerate -m "descricao"
uv run alembic upgrade head
```
