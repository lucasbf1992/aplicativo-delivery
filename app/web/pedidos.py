"""Faixa de pedidos do /admin: lista com filtros (T8.7, T8.8), detalhe (T8.9), ações (T8.10) e
atualização a cada 5 s por HTMX (T8.11). Usa os serviços de app/services, não a API /erp."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.core.database import Database
from app.services import acoes, catalogo, maquina_pedido, pedidos
from app.services.maquina_pedido import TransicaoInvalida
from app.web.acesso import DEPENDENCIAS_PROTEGIDAS
from app.web.templating import pagina

router = APIRouter(
    prefix="/admin/pedidos", include_in_schema=False, dependencies=DEPENDENCIAS_PROTEGIDAS
)

STATUS_OPCOES = (
    "CREATED",
    "CONFIRMED",
    "PREPARING",
    "READY_FOR_PICKUP",
    "DISPATCHED",
    "PICKED_UP",
    "DELIVERED",
    "CONCLUDED",
    "CANCELLED",
)
TIPO_OPCOES = ("DELIVERY", "TAKEOUT", "INDOOR")
# Ações de operação que a tela oferece (cancelamento fica fora desta fase).
ACOES_ADMIN = ("confirm", "preparing", "readyForPickup", "pickedUp", "dispatch", "delivered")
ROTULOS = {
    "confirm": "Confirmar",
    "preparing": "Em preparo",
    "readyForPickup": "Pronto para retirada",
    "pickedUp": "Retirado",
    "dispatch": "Despachar",
    "delivered": "Entregue",
}
MENSAGENS_DO_ENVIO = {
    "OK": ("Ação enviada à OA.", "ok"),
    "IDEMPOTENTE": ("O pedido já estava nesse status: nada foi enviado.", "ok"),
    "PENDENTE": ("A OA não respondeu. A ação ficou pendente e será reenviada.", "erro"),
    "ESGOTADA": ("A OA não respondeu após as tentativas. A ação foi desistida.", "erro"),
}


class Filtros:
    """Filtros da lista, lidos da query string. Valor vazio vira None."""

    def __init__(
        self,
        status: Annotated[str | None, Query()] = None,
        tipo: Annotated[str | None, Query()] = None,
        merchant_id: Annotated[str | None, Query()] = None,
    ) -> None:
        self.status = status or None
        self.tipo = tipo or None
        self.merchant_id = merchant_id or None


Sessao = Annotated[AsyncSession, Depends(get_session)]
FiltrosDaQuery = Annotated[Filtros, Depends()]


async def _nomes_dos_restaurantes(session: AsyncSession) -> dict[str, str]:
    return {m.id: m.basic_info.get("name", m.id) for m in await catalogo.listar(session)}


async def _contexto_lista(session: AsyncSession, filtros: Filtros) -> dict:
    total, linhas = await pedidos.listar(
        session, status=filtros.status, tipo=filtros.tipo, merchant_id=filtros.merchant_id
    )
    nomes = await _nomes_dos_restaurantes(session)
    return {
        "total": total,
        "itens": linhas,
        "nomes": nomes,
        "filtros": filtros,
    }


@router.get("")
async def lista(request: Request, session: Sessao, filtros: FiltrosDaQuery) -> Response:
    nomes = await _nomes_dos_restaurantes(session)
    return pagina(
        request,
        "pedidos/lista.html",
        status_opcoes=STATUS_OPCOES,
        tipo_opcoes=TIPO_OPCOES,
        restaurantes=sorted(nomes.items(), key=lambda par: par[1]),
        **await _contexto_lista(session, filtros),
    )


@router.get("/tabela")
async def tabela(request: Request, session: Sessao, filtros: FiltrosDaQuery) -> Response:
    """Fragmento que o HTMX troca a cada 5 s (e quando um filtro muda)."""
    return pagina(request, "pedidos/_lista.html", **await _contexto_lista(session, filtros))


async def _painel_de_acoes(
    request: Request,
    session: AsyncSession,
    pedido,
    mensagem: str | None = None,
    tipo_mensagem: str = "ok",
) -> Response:
    andamento, cancelamento = await pedidos.estado_atual(request.app.state.db.sessionmaker, pedido)
    return pagina(
        request,
        "pedidos/_acoes.html",
        pedido_id=pedido.id,
        disponiveis=maquina_pedido.disponiveis(pedido.dados, andamento, cancelamento, ACOES_ADMIN),
        rotulos=ROTULOS,
        mensagem=mensagem,
        tipo_mensagem=tipo_mensagem,
    )


@router.get("/{pedido_id}")
async def detalhe(request: Request, pedido_id: str, session: Sessao) -> Response:
    pedido = await pedidos.ler(session, pedido_id)
    if pedido is None:
        return pagina(request, "erro.html", 404, erro=f"Pedido {pedido_id} não existe.")
    nomes = await _nomes_dos_restaurantes(session)
    andamento, cancelamento = await pedidos.estado_atual(request.app.state.db.sessionmaker, pedido)
    return pagina(
        request,
        "pedidos/detalhe.html",
        pedido=pedido,
        eventos=await pedidos.eventos(session, pedido_id),
        nome_restaurante=nomes.get(pedido.merchant_id, pedido.merchant_id),
        pedido_id=pedido_id,
        disponiveis=maquina_pedido.disponiveis(pedido.dados, andamento, cancelamento, ACOES_ADMIN),
        rotulos=ROTULOS,
        mensagem=None,
        tipo_mensagem="ok",
    )


@router.post("/{pedido_id}/acoes/{acao}")
async def agir(request: Request, pedido_id: str, acao: str, session: Sessao) -> Response:
    """Envia a ação à OA pelo mesmo serviço da API. Devolve o painel de ações com o resultado."""
    if acao not in ACOES_ADMIN:
        return pagina(request, "erro.html", 404, erro="Ação desconhecida.")
    app_db: Database = request.app.state.db
    pedido = await pedidos.ler(session, pedido_id)
    if pedido is None:
        return pagina(request, "erro.html", 404, erro="Pedido não existe.")
    try:
        resultado = await acoes.executar(
            app_db.sessionmaker, request.app.state.http, pedido_id, acao
        )
    except TransicaoInvalida as erro:
        mensagem, tipo = str(erro), "erro"
    except acoes.AcaoRecusada as erro:
        mensagem, tipo = f"A OA recusou {ROTULOS[acao]}: {erro.motivo}", "erro"
    else:
        mensagem, tipo = MENSAGENS_DO_ENVIO[resultado]
    await session.refresh(pedido)
    return await _painel_de_acoes(request, session, pedido, mensagem, tipo)
