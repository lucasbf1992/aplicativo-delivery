"""Importação de merchant no formato Open Delivery (upsert por ID, idempotente).

Usada pela CLI (scripts/importar_merchant.py) e pela rota POST /erp/merchants/import.
Rodar duas vezes com o mesmo JSON deixa o banco igual ao da primeira vez: o merchant é
atualizado pelo ID, objetos que não estão mais no arquivo são removidos e o `lastUpdate` é o do
arquivo (não o de agora), então a importação não depende de quando é executada.
"""

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.opendelivery import merchant as od
from app.services import catalogo


@dataclass(frozen=True)
class Importacao:
    merchant_id: str
    criado: bool
    # Só vem preenchida quando o merchant foi criado nesta importação.
    api_key: str | None


async def importar_merchant(session: AsyncSession, doc: od.Merchant) -> Importacao:
    try:
        catalogo.validar_referencias(doc)
        criado, chave = await catalogo.gravar(session, doc)
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    return Importacao(merchant_id=doc.id, criado=criado, api_key=chave)
