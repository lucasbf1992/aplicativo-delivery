"""CRUD ERP de merchants e de seu cardápio (`/erp/merchants/...`).

Sem autenticação por enquanto: a Fase 2 não define quem pode usar o ERP. Ver a nota no README.
"""

from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import TypeAdapter, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.schemas.erp.merchant import MerchantDados, MerchantNovo
from app.schemas.opendelivery import merchant as od
from app.schemas.opendelivery.common import DateTime, ODModel
from app.services import catalogo, importacao, integracao

router = APIRouter(prefix="/erp/merchants", tags=["erp"])

Sessao = Annotated[AsyncSession, Depends(get_session)]
_data_od = TypeAdapter(DateTime)  # mesma serialização de datas da spec usada no Merchant


def _avisar_oa(request: Request, background: BackgroundTasks, merchant_id: str) -> None:
    """Depois da resposta, avisa as OAs vinculadas que o cardápio mudou. Não bloqueia a gravação."""
    background.add_task(
        integracao.notificar_cardapio_em_segundo_plano,
        request.app.state.db.sessionmaker,
        request.app.state.http,
        merchant_id,
    )


async def _executar(operacao):
    """Aguarda a operação e converte erros de domínio e de validação em códigos HTTP."""
    try:
        return await operacao
    except catalogo.NaoEncontrado as e:
        raise HTTPException(404, str(e)) from e
    except catalogo.Conflito as e:
        raise HTTPException(409, str(e)) from e
    except catalogo.CatalogoInvalido as e:
        raise HTTPException(422, e.erros) from e
    except ValidationError as e:
        raise HTTPException(
            422, [{"loc": list(x["loc"]), "msg": x["msg"]} for x in e.errors()]
        ) from e


# ---------------------------------------------------------------- merchant


@router.get("")
async def listar_merchants(session: Sessao) -> list[dict]:
    return [
        {
            "id": m.id,
            "name": m.basic_info.get("name"),
            "status": m.status,
            "lastUpdate": _data_od.dump_python(m.last_update, mode="json"),
        }
        for m in await catalogo.listar(session)
    ]


@router.post("", status_code=201)
async def criar_merchant(corpo: MerchantNovo, session: Sessao) -> dict:
    """Cadastra o merchant (sem cardápio ainda) e devolve a API key. Ela aparece só aqui."""
    merchant_id = corpo.id or f"{corpo.basicInfo.document}-{uuid4()}"
    try:
        doc = od.Merchant.model_validate(
            {
                "lastUpdate": catalogo.agora(),
                "TTL": corpo.TTL,
                "id": merchant_id,
                "status": corpo.status,
                "basicInfo": corpo.basicInfo.to_od(),
                "services": [],
                "menus": [],
                "categories": [],
                "itemOffers": [],
                "items": [],
            }
        )
    except ValidationError as e:
        raise HTTPException(
            422, [{"loc": list(x["loc"]), "msg": x["msg"]} for x in e.errors()]
        ) from e
    chave = await _executar(catalogo.criar(session, doc))
    return {"id": merchant_id, "apiKey": chave}


@router.post("/import")
async def importar(
    corpo: od.Merchant, request: Request, background: BackgroundTasks, session: Sessao
) -> dict:
    """Importa um merchant no formato Open Delivery (upsert por ID, idempotente)."""
    resultado = await _executar(importacao.importar_merchant(session, corpo))
    _avisar_oa(request, background, resultado.merchant_id)
    return {"id": resultado.merchant_id, "criado": resultado.criado, "apiKey": resultado.api_key}


@router.get("/{merchant_id}")
async def ler_merchant(merchant_id: str, session: Sessao) -> dict:
    doc = await _executar(catalogo.ler(session, merchant_id))
    return doc.to_od()


@router.put("/{merchant_id}")
async def atualizar_merchant(
    merchant_id: str,
    corpo: MerchantDados,
    request: Request,
    background: BackgroundTasks,
    session: Sessao,
) -> dict:
    def mutacao(doc: dict) -> None:
        doc["status"] = corpo.status
        doc["TTL"] = corpo.TTL
        doc["basicInfo"] = corpo.basicInfo.to_od()

    doc = await _executar(catalogo.alterar(session, merchant_id, mutacao))
    _avisar_oa(request, background, merchant_id)
    return doc.to_od()


@router.delete("/{merchant_id}", status_code=204)
async def remover_merchant(merchant_id: str, session: Sessao) -> Response:
    await _executar(catalogo.remover(session, merchant_id))
    return Response(status_code=204)


@router.post("/{merchant_id}/api-key")
async def rotacionar_api_key(merchant_id: str, session: Sessao) -> dict:
    """Gera nova API key e invalida a anterior. A nova chave aparece só nesta resposta."""
    chave = await _executar(catalogo.rotacionar_chave(session, merchant_id))
    return {"apiKey": chave}


# ---------------------------------------------------------------- cardápio e serviços
#
# Cada coleção da spec ganha: listar, criar, ler, substituir (PUT) e apagar. A operação
# altera o merchant em formato Open Delivery e passa por `catalogo.alterar`, então toda
# mudança é validada pelo schema e pelas referências, e atualiza o `lastUpdate`.
# Os horários de um serviço vêm dentro do próprio serviço (campo `serviceHours`).


def _posicao(lista: list[dict], id_: str) -> int | None:
    for i, objeto in enumerate(lista):
        if objeto["id"] == id_:
            return i
    return None


def _registrar_colecao(caminho: str, chave: str, schema: type[ODModel]) -> None:
    base = f"/{{merchant_id}}/{caminho}"

    @router.get(base, name=f"listar_{chave}")
    async def listar(merchant_id: str, session: Sessao) -> list[dict]:
        doc = await _executar(catalogo.ler(session, merchant_id))
        return doc.to_od().get(chave, [])

    @router.post(base, status_code=201, name=f"criar_{chave}")
    async def criar(
        merchant_id: str,
        corpo: schema,  # type: ignore[valid-type]
        request: Request,
        background: BackgroundTasks,
        session: Sessao,
    ) -> dict:
        def mutacao(doc: dict) -> None:
            lista = doc.setdefault(chave, [])
            if _posicao(lista, corpo.id) is not None:  # type: ignore[attr-defined]
                raise catalogo.Conflito(f"{chave} {corpo.id} já existe")  # type: ignore[attr-defined]
            lista.append(corpo.to_od())  # type: ignore[attr-defined]

        await _executar(catalogo.alterar(session, merchant_id, mutacao))
        _avisar_oa(request, background, merchant_id)
        return corpo.to_od()  # type: ignore[attr-defined]

    @router.get(f"{base}/{{objeto_id}}", name=f"ler_{chave}")
    async def ler(merchant_id: str, objeto_id: str, session: Sessao) -> dict:
        doc = await _executar(catalogo.ler(session, merchant_id))
        lista = doc.to_od().get(chave, [])
        i = _posicao(lista, objeto_id)
        if i is None:
            raise HTTPException(404, f"{chave} {objeto_id} não existe")
        return lista[i]

    @router.put(f"{base}/{{objeto_id}}", name=f"substituir_{chave}")
    async def substituir(
        merchant_id: str,
        objeto_id: str,
        corpo: schema,  # type: ignore[valid-type]
        request: Request,
        background: BackgroundTasks,
        session: Sessao,
    ) -> dict:
        if corpo.id != objeto_id:  # type: ignore[attr-defined]
            raise HTTPException(422, "o id do corpo precisa ser igual ao da URL")

        def mutacao(doc: dict) -> None:
            lista = doc.get(chave) or []
            i = _posicao(lista, objeto_id)
            if i is None:
                raise catalogo.NaoEncontrado(f"{chave} {objeto_id} não existe")
            lista[i] = corpo.to_od()  # type: ignore[attr-defined]

        await _executar(catalogo.alterar(session, merchant_id, mutacao))
        _avisar_oa(request, background, merchant_id)
        return corpo.to_od()  # type: ignore[attr-defined]

    @router.delete(f"{base}/{{objeto_id}}", status_code=204, name=f"apagar_{chave}")
    async def apagar(
        merchant_id: str,
        objeto_id: str,
        request: Request,
        background: BackgroundTasks,
        session: Sessao,
    ) -> Response:
        def mutacao(doc: dict) -> None:
            lista = doc.get(chave) or []
            i = _posicao(lista, objeto_id)
            if i is None:
                raise catalogo.NaoEncontrado(f"{chave} {objeto_id} não existe")
            del lista[i]

        await _executar(catalogo.alterar(session, merchant_id, mutacao))
        _avisar_oa(request, background, merchant_id)
        return Response(status_code=204)


_registrar_colecao("services", "services", od.Service)
_registrar_colecao("menus", "menus", od.Menu)
_registrar_colecao("categories", "categories", od.Category)
_registrar_colecao("items", "items", od.Item)
_registrar_colecao("item-offers", "itemOffers", od.ItemOffer)
_registrar_colecao("option-groups", "optionGroups", od.OptionGroup)
_registrar_colecao("availabilities", "availabilities", od.Availability)
