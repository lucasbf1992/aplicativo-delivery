"""Importa um merchant no formato Open Delivery para o banco do ERP.

Uso (depois de `uv run alembic upgrade head`):
    uv run python scripts/importar_merchant.py seed/restaurante_exemplo.json

Idempotente: rodar de novo atualiza o mesmo merchant pelo ID, sem duplicar nada.
Na primeira importação imprime a API key; ela não pode ser recuperada depois.
"""

import asyncio
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from pydantic import ValidationError  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.database import Database  # noqa: E402
from app.schemas.opendelivery.merchant import Merchant  # noqa: E402
from app.services import catalogo, importacao  # noqa: E402


async def importar_dados(dados: dict, database_url: str) -> importacao.Importacao:
    doc = Merchant.model_validate(dados)  # ValidationError se o JSON não for um Merchant
    db = Database(database_url)
    try:
        async with db.sessionmaker() as session:
            return await importacao.importar_merchant(session, doc)
    finally:
        await db.dispose()


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("uso: uv run python scripts/importar_merchant.py <arquivo.json>", file=sys.stderr)
        return 2
    dados = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    try:
        resultado = asyncio.run(importar_dados(dados, get_settings().database_url))
    except ValidationError as e:
        for erro in e.errors():
            print(f"{'.'.join(str(p) for p in erro['loc'])}: {erro['msg']}", file=sys.stderr)
        return 1
    except catalogo.CatalogoInvalido as e:
        for erro in e.erros:
            print(erro, file=sys.stderr)
        return 1
    except catalogo.Conflito as e:
        print(e, file=sys.stderr)
        return 1
    estado = "criado" if resultado.criado else "atualizado"
    print(f"merchant {resultado.merchant_id} {estado}")
    if resultado.api_key:
        print(f"API key (guarde agora; não será mostrada de novo): {resultado.api_key}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
