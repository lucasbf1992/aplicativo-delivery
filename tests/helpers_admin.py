"""Helpers dos testes do /admin: leitura do merchant direto do banco (o que a tela gravou)."""

from app.services import catalogo


async def doc_do_banco(app, merchant_id: str) -> dict:
    async with app.state.db.sessionmaker() as session:
        return (await catalogo.ler(session, merchant_id)).to_od()


async def existe_no_banco(app, merchant_id: str) -> bool:
    async with app.state.db.sessionmaker() as session:
        try:
            await catalogo.ler(session, merchant_id)
        except catalogo.NaoEncontrado:
            return False
    return True
