"""Cardápio do restaurante no /admin (T8.18–T8.23): menus, categorias, itens, ofertas (por serviço),
grupos de opções com opções, e disponibilidades. Cada coleção tem lista, criar, editar e apagar.

Tudo passa por catalogo.alterar (valida o merchant inteiro e as referências). Ao apagar, o id some
também das listas que o referenciam (categoryId, itemOfferId, availabilityId, optionGroupsId).
"""

from typing import Annotated, Any
from uuid import uuid4

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.services import catalogo
from app.web import formularios
from app.web.acesso import DEPENDENCIAS_PROTEGIDAS
from app.web.restaurantes import _nao_achado
from app.web.templating import pagina

router = APIRouter(
    prefix="/admin/restaurantes/{merchant_id}/cardapio",
    include_in_schema=False,
    dependencies=DEPENDENCIAS_PROTEGIDAS,
)
Sessao = Annotated[AsyncSession, Depends(get_session)]

UNIDADES = ("UN", "KG", "L", "OZ", "LB", "GAL")
DIAS = ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY")
PRECOS_DE_OPCOES = ("SUM", "MAX", "AVG")
REFERENCIAS = ("categoryId", "itemOfferId", "availabilityId", "optionGroupsId")
MULTI = ("dias", "disponibilidades", "grupos")
TITULOS = {
    "menus": "Menus",
    "categories": "Categorias",
    "items": "Itens",
    "itemOffers": "Ofertas do item (por serviço)",
    "optionGroups": "Grupos de opções e opções",
    "availabilities": "Disponibilidades",
}


def _tirar_refs(no: Any, id_: str) -> None:
    """Remove `id_` de todas as listas de referência, em qualquer nível do merchant."""
    if isinstance(no, dict):
        for chave, valor in no.items():
            if chave in REFERENCIAS and isinstance(valor, list):
                if id_ in valor:
                    valor.remove(id_)
            else:
                _tirar_refs(valor, id_)
    elif isinstance(no, list):
        for item in no:
            _tirar_refs(item, id_)


def _preco(texto: str) -> dict:
    valor = float(texto.replace(",", "."))
    if valor < 0:
        raise ValueError("preço não pode ser negativo")
    return {"value": valor, "originalValue": valor, "currency": "BRL"}


def _periodo(inicio: str, fim: str) -> dict:
    return {"startTime": formularios.hora(inicio), "endTime": formularios.hora(fim)}


def _ache(lista: list[dict], id_: str) -> dict:
    for obj in lista:
        if obj["id"] == id_:
            return obj
    raise catalogo.NaoEncontrado(f"objeto {id_} não existe")


def _categorias_com_servico(doc: dict) -> list[tuple[str, str]]:
    """Categorias para a oferta: rótulo com o cardápio e os serviços que o usam."""
    servicos_por_menu: dict[str, list[str]] = {}
    for servico in doc.get("services", []):
        servicos_por_menu.setdefault(servico["menuId"], []).append(servico["serviceType"])
    opcoes = []
    for menu in doc.get("menus", []):
        for cat_id in menu.get("categoryId", []):
            cat = next((c for c in doc.get("categories", []) if c["id"] == cat_id), None)
            if cat is None:
                continue
            servicos = ", ".join(servicos_por_menu.get(menu["id"], [])) or "sem serviço"
            opcoes.append((cat_id, f"{cat['name']} (menu {menu['name']}; {servicos})"))
    return opcoes


def _campos(colecao: str, doc: dict) -> list[dict]:
    """Campos do formulário de cada coleção, com as opções que vêm do próprio merchant."""
    menus = [(m["id"], m["name"]) for m in doc.get("menus", [])]
    itens = [(i["id"], i["name"]) for i in doc.get("items", [])]
    disponibilidades = [
        (a["id"], a.get("startDate") or a["id"][:8]) for a in doc.get("availabilities", [])
    ]
    grupos = [(g["id"], g["name"]) for g in doc.get("optionGroups", [])]
    dias = [(d, d) for d in DIAS]
    campos = {
        "menus": [
            {"nome": "nome", "rotulo": "Nome", "obrigatorio": True},
            {"nome": "descricao", "rotulo": "Descrição"},
        ],
        "categories": [
            {"nome": "nome", "rotulo": "Nome", "obrigatorio": True},
            {
                "nome": "menu_id",
                "rotulo": "Cardápio",
                "tipo": "select",
                "opcoes": menus,
                "obrigatorio": True,
            },
            {
                "nome": "disponibilidades",
                "rotulo": "Disponibilidades",
                "tipo": "multi",
                "opcoes": disponibilidades,
            },
        ],
        "items": [
            {"nome": "nome", "rotulo": "Nome", "obrigatorio": True},
            {"nome": "descricao", "rotulo": "Descrição"},
            {
                "nome": "unidade",
                "rotulo": "Unidade",
                "tipo": "select",
                "opcoes": [(u, u) for u in UNIDADES],
            },
            {"nome": "imagem", "rotulo": "URL da imagem"},
        ],
        "itemOffers": [
            {
                "nome": "item_id",
                "rotulo": "Item",
                "tipo": "select",
                "opcoes": itens,
                "obrigatorio": True,
            },
            {
                "nome": "categoria_id",
                "rotulo": "Categoria (define o serviço)",
                "tipo": "select",
                "opcoes": _categorias_com_servico(doc),
                "obrigatorio": True,
            },
            {"nome": "preco", "rotulo": "Preço (ex.: 25.90)", "obrigatorio": True},
            {
                "nome": "disponibilidades",
                "rotulo": "Disponibilidades",
                "tipo": "multi",
                "opcoes": disponibilidades,
            },
            {"nome": "grupos", "rotulo": "Grupos de opções", "tipo": "multi", "opcoes": grupos},
        ],
        "optionGroups": [
            {"nome": "nome", "rotulo": "Nome", "obrigatorio": True},
            {"nome": "minimo", "rotulo": "Mínimo", "tipo": "number", "obrigatorio": True},
            {"nome": "maximo", "rotulo": "Máximo", "tipo": "number", "obrigatorio": True},
            {
                "nome": "metodo_preco",
                "rotulo": "Preço",
                "tipo": "select",
                "opcoes": [(p, p) for p in PRECOS_DE_OPCOES],
            },
        ],
        "availabilities": [
            {"nome": "inicio_data", "rotulo": "Data inicial (AAAA-MM-DD)", "tipo": "date"},
            {"nome": "fim_data", "rotulo": "Data final (AAAA-MM-DD)", "tipo": "date"},
            {
                "nome": "dias",
                "rotulo": "Dias",
                "tipo": "multi",
                "opcoes": dias,
                "obrigatorio": True,
            },
            {"nome": "inicio", "rotulo": "Início (HH:MM)", "obrigatorio": True, "valor": "18:00"},
            {"nome": "fim", "rotulo": "Fim (HH:MM)", "obrigatorio": True, "valor": "23:00"},
        ],
    }
    return campos[colecao]


def _faltando(colecao: str, f: dict, doc: dict) -> list[str]:
    """Campos obrigatórios vazios: o schema aceita nome vazio, então a tela confere antes."""
    erros = []
    for campo in _campos(colecao, doc):
        valor = f.get(campo["nome"])
        vazio = not valor if isinstance(valor, list) else not (valor or "").strip()
        if campo.get("obrigatorio") and vazio:
            erros.append(f"{campo['rotulo']}: campo obrigatório")
    return erros


def _criar(colecao: str, f: dict, doc: dict) -> None:
    """Acrescenta o objeto novo ao merchant (e à lista que o referencia, quando houver)."""
    id_ = str(uuid4())
    if colecao == "menus":
        doc.setdefault("menus", []).append(
            {
                "id": id_,
                "name": f["nome"],
                "description": f.get("descricao") or None,
                "externalCode": id_,
                "categoryId": [],
            }
        )
    elif colecao == "categories":
        cat = {
            "id": id_,
            "index": len(doc.get("categories", [])),
            "name": f["nome"],
            "externalCode": id_,
            "status": "AVAILABLE",
            "itemOfferId": [],
        }
        if f.get("disponibilidades"):
            cat["availabilityId"] = f["disponibilidades"]
        doc.setdefault("categories", []).append(cat)
        _ache(doc.get("menus", []), f["menu_id"]).setdefault("categoryId", []).append(id_)
    elif colecao == "items":
        item = {
            "id": id_,
            "name": f["nome"],
            "description": f.get("descricao", ""),
            "externalCode": id_,
            "status": "AVAILABLE",
            "unit": f["unidade"],
        }
        if f.get("imagem"):
            item["image"] = {"URL": formularios.url_http(f["imagem"], "imagem")}
        doc.setdefault("items", []).append(item)
    elif colecao == "itemOffers":
        oferta = {
            "id": id_,
            "itemId": f["item_id"],
            "index": len(doc.get("itemOffers", [])),
            "status": "AVAILABLE",
            "price": _preco(f["preco"]),
        }
        if f.get("disponibilidades"):
            oferta["availabilityId"] = f["disponibilidades"]
        if f.get("grupos"):
            oferta["optionGroupsId"] = f["grupos"]
        doc.setdefault("itemOffers", []).append(oferta)
        _ache(doc.get("categories", []), f["categoria_id"]).setdefault("itemOfferId", []).append(
            id_
        )
    elif colecao == "optionGroups":
        doc.setdefault("optionGroups", []).append(
            {
                "id": id_,
                "index": len(doc.get("optionGroups", [])),
                "name": f["nome"],
                "externalCode": id_,
                "status": "AVAILABLE",
                "minPermitted": int(f["minimo"]),
                "maxPermitted": int(f["maximo"]),
                "priceMethod": f.get("metodo_preco", "SUM"),
                "options": [],
            }
        )
    elif colecao == "availabilities":
        disponibilidade: dict = {
            "id": id_,
            "hours": [{"dayOfWeek": f["dias"], "timePeriods": _periodo(f["inicio"], f["fim"])}],
        }
        if f.get("inicio_data"):
            disponibilidade["startDate"] = f["inicio_data"]
        if f.get("fim_data"):
            disponibilidade["endDate"] = f["fim_data"]
        doc.setdefault("availabilities", []).append(disponibilidade)


def _editar(colecao: str, f: dict, obj: dict) -> None:
    if colecao == "menus":
        obj["name"] = f["nome"]
        obj["description"] = f.get("descricao") or None
    elif colecao == "categories":
        obj["name"] = f["nome"]
        if f.get("disponibilidades"):
            obj["availabilityId"] = f["disponibilidades"]
        else:
            obj.pop("availabilityId", None)
    elif colecao == "items":
        obj["name"] = f["nome"]
        obj["description"] = f.get("descricao", "")
        obj["unit"] = f["unidade"]
        if f.get("imagem"):
            obj["image"] = {"URL": formularios.url_http(f["imagem"], "imagem")}
        else:
            obj.pop("image", None)
    elif colecao == "itemOffers":
        obj["itemId"] = f["item_id"]
        obj["price"] = _preco(f["preco"])
        for chave, valores in (
            ("availabilityId", f.get("disponibilidades")),
            ("optionGroupsId", f.get("grupos")),
        ):
            if valores:
                obj[chave] = valores
            else:
                obj.pop(chave, None)
    elif colecao == "optionGroups":
        obj["name"] = f["nome"]
        obj["minPermitted"] = int(f["minimo"])
        obj["maxPermitted"] = int(f["maximo"])
        obj["priceMethod"] = f.get("metodo_preco", "SUM")
    elif colecao == "availabilities":
        obj["hours"] = [{"dayOfWeek": f["dias"], "timePeriods": _periodo(f["inicio"], f["fim"])}]
        obj["startDate"] = f.get("inicio_data") or None
        obj["endDate"] = f.get("fim_data") or None


def _valores(colecao: str, obj: dict) -> dict:
    """Valores para preencher o formulário de edição."""
    if colecao == "menus":
        return {"nome": obj["name"], "descricao": obj.get("description") or ""}
    if colecao == "categories":
        return {"nome": obj["name"], "disponibilidades": obj.get("availabilityId", [])}
    if colecao == "items":
        return {
            "nome": obj["name"],
            "descricao": obj.get("description", ""),
            "unidade": obj["unit"],
            "imagem": obj.get("image", {}).get("URL", ""),
        }
    if colecao == "itemOffers":
        return {
            "item_id": obj["itemId"],
            "preco": str(obj["price"]["value"]),
            "disponibilidades": obj.get("availabilityId", []),
            "grupos": obj.get("optionGroupsId", []),
        }
    if colecao == "optionGroups":
        return {
            "nome": obj["name"],
            "minimo": str(obj["minPermitted"]),
            "maximo": str(obj["maxPermitted"]),
            "metodo_preco": obj["priceMethod"],
        }
    hora = obj["hours"][0]
    return {
        "inicio_data": obj.get("startDate") or "",
        "fim_data": obj.get("endDate") or "",
        "dias": hora["dayOfWeek"],
        "inicio": hora["timePeriods"]["startTime"][:5],
        "fim": hora["timePeriods"]["endTime"][:5],
    }


def _linha(colecao: str, obj: dict, doc: dict) -> list[str]:
    """Colunas da lista de cada coleção."""
    if colecao == "menus":
        return [obj["name"], str(len(obj.get("categoryId", [])))]
    if colecao == "categories":
        menu = next(
            (m["name"] for m in doc.get("menus", []) if obj["id"] in m.get("categoryId", [])), "—"
        )
        return [obj["name"], menu, str(len(obj.get("itemOfferId", [])))]
    if colecao == "items":
        return [
            obj["name"],
            obj["unit"],
            str(sum(1 for o in doc.get("itemOffers", []) if o["itemId"] == obj["id"])),
        ]
    if colecao == "itemOffers":
        item = next(
            (i["name"] for i in doc.get("items", []) if i["id"] == obj["itemId"]), obj["itemId"]
        )
        return [item, f"{obj['price']['value']:.2f}", str(len(obj.get("optionGroupsId", [])))]
    if colecao == "optionGroups":
        return [
            obj["name"],
            f"{obj['minPermitted']}–{obj['maxPermitted']}",
            str(len(obj.get("options", []))),
        ]
    dias = ", ".join(d for h in obj["hours"] for d in h["dayOfWeek"])
    return [obj.get("startDate") or "—", obj.get("endDate") or "—", dias]


COLUNAS = {
    "menus": ["Nome", "Categorias"],
    "categories": ["Nome", "Cardápio", "Ofertas"],
    "items": ["Nome", "Unidade", "Ofertas"],
    "itemOffers": ["Item", "Preço", "Grupos"],
    "optionGroups": ["Nome", "Min–máx", "Opções"],
    "availabilities": ["Início", "Fim", "Dias"],
}


async def _pagina_colecao(
    request: Request,
    session: AsyncSession,
    merchant_id: str,
    colecao: str,
    editando: str | None = None,
    valores: dict | None = None,
    mensagem: str | None = None,
    tipo: str = "ok",
    erros: list[str] | None = None,
    status: int = 200,
) -> Response:
    if colecao not in TITULOS:
        return pagina(request, "erro.html", 404, erro="Coleção desconhecida.")
    doc = (await catalogo.ler(session, merchant_id)).to_od()
    return pagina(
        request,
        "cardapio/colecao.html",
        status,
        merchant_id=merchant_id,
        colecao=colecao,
        titulo=TITULOS[colecao],
        colunas=COLUNAS[colecao],
        objetos=doc.get(colecao, []),
        doc=doc,
        campos=_campos(colecao, doc),
        editando=editando,
        valores=valores or {},
        linha=lambda obj: _linha(colecao, obj, doc),
        mensagem=mensagem,
        tipo=tipo,
        erros=erros or [],
        grupos=doc.get("optionGroups", []),
        itens=doc.get("items", []),
        serve_opcoes=colecao == "optionGroups",
    )


async def _formulario(request: Request) -> dict:
    f = await formularios.campos(request)
    for nome in MULTI:
        f[nome] = await formularios.listas(request, nome)
    return f


def _colecao_desconhecida(request: Request) -> Response:
    return pagina(request, "erro.html", 404, erro="Coleção desconhecida.")


async def _pagina(request, session, merchant_id: str, colecao: str, **kw) -> Response:
    """Tela da coleção; restaurante inexistente vira 404 (e não 500)."""
    try:
        return await _pagina_colecao(request, session, merchant_id, colecao, **kw)
    except catalogo.NaoEncontrado:
        return _nao_achado(request, merchant_id)


@router.get("/{colecao}")
async def lista(request: Request, merchant_id: str, colecao: str, session: Sessao) -> Response:
    return await _pagina(request, session, merchant_id, colecao)


@router.post("/{colecao}")
async def criar(request: Request, merchant_id: str, colecao: str, session: Sessao) -> Response:
    if colecao not in TITULOS:
        return _colecao_desconhecida(request)
    f = await _formulario(request)
    try:
        doc = (await catalogo.ler(session, merchant_id)).to_od()
    except catalogo.NaoEncontrado:
        return _nao_achado(request, merchant_id)
    if faltando := _faltando(colecao, f, doc):
        return await _pagina(
            request,
            session,
            merchant_id,
            colecao,
            valores=f,
            mensagem="Não salvei.",
            tipo="erro",
            erros=faltando,
            status=422,
        )
    try:
        await catalogo.alterar(session, merchant_id, lambda doc: _criar(colecao, f, doc))
    except (
        ValidationError,
        catalogo.CatalogoInvalido,
        catalogo.NaoEncontrado,
        ValueError,
        KeyError,
    ) as erro:
        return await _pagina(
            request,
            session,
            merchant_id,
            colecao,
            valores=f,
            mensagem="Não salvei.",
            tipo="erro",
            erros=formularios.mensagens(erro)
            if not isinstance(erro, KeyError)
            else [f"campo obrigatório ausente: {erro.args[0]}"],
            status=422,
        )
    return await _pagina(request, session, merchant_id, colecao, mensagem="Criado.")


@router.get("/{colecao}/{objeto_id}/editar")
async def editar_pagina(
    request: Request, merchant_id: str, colecao: str, objeto_id: str, session: Sessao
) -> Response:
    if colecao not in TITULOS:
        return _colecao_desconhecida(request)
    try:
        doc = (await catalogo.ler(session, merchant_id)).to_od()
        obj = _ache(doc.get(colecao, []), objeto_id)
    except catalogo.NaoEncontrado as erro:
        return pagina(request, "erro.html", 404, erro=str(erro))
    return await _pagina(
        request, session, merchant_id, colecao, editando=objeto_id, valores=_valores(colecao, obj)
    )


@router.post("/{colecao}/{objeto_id}/editar")
async def editar(
    request: Request, merchant_id: str, colecao: str, objeto_id: str, session: Sessao
) -> Response:
    if colecao not in TITULOS:
        return _colecao_desconhecida(request)
    f = await _formulario(request)
    try:
        doc = (await catalogo.ler(session, merchant_id)).to_od()
    except catalogo.NaoEncontrado:
        return _nao_achado(request, merchant_id)
    if faltando := _faltando(colecao, f, doc):
        return await _pagina(
            request,
            session,
            merchant_id,
            colecao,
            editando=objeto_id,
            valores=f,
            mensagem="Não salvei.",
            tipo="erro",
            erros=faltando,
            status=422,
        )

    def mutacao(doc: dict) -> None:
        _editar(colecao, f, _ache(doc.get(colecao, []), objeto_id))

    try:
        await catalogo.alterar(session, merchant_id, mutacao)
    except (
        ValidationError,
        catalogo.CatalogoInvalido,
        catalogo.NaoEncontrado,
        ValueError,
        KeyError,
    ) as erro:
        return await _pagina(
            request,
            session,
            merchant_id,
            colecao,
            editando=objeto_id,
            valores=f,
            mensagem="Não salvei.",
            tipo="erro",
            erros=formularios.mensagens(erro)
            if not isinstance(erro, KeyError)
            else [f"campo obrigatório ausente: {erro.args[0]}"],
            status=422,
        )
    return await _pagina(request, session, merchant_id, colecao, mensagem="Alterado.")


@router.post("/{colecao}/{objeto_id}/apagar")
async def apagar(
    request: Request, merchant_id: str, colecao: str, objeto_id: str, session: Sessao
) -> Response:
    if colecao not in TITULOS:
        return _colecao_desconhecida(request)

    def mutacao(doc: dict) -> None:
        _ache(doc.get(colecao, []), objeto_id)  # inexistente: 404, sem gravar nada
        doc[colecao] = [o for o in doc.get(colecao, []) if o["id"] != objeto_id]
        _tirar_refs(doc, objeto_id)

    try:
        await catalogo.alterar(session, merchant_id, mutacao)
    except catalogo.NaoEncontrado as erro:
        return pagina(request, "erro.html", 404, erro=str(erro))
    except (ValidationError, catalogo.CatalogoInvalido) as erro:
        return await _pagina(
            request,
            session,
            merchant_id,
            colecao,
            mensagem="Não apaguei.",
            tipo="erro",
            erros=formularios.mensagens(erro),
            status=422,
        )
    return await _pagina(request, session, merchant_id, colecao, mensagem="Apagado.")


@router.post("/optionGroups/{grupo_id}/opcoes")
async def criar_opcao(
    request: Request, merchant_id: str, grupo_id: str, session: Sessao
) -> Response:
    """Opção dentro de um grupo: um item, com preço próprio."""
    f = await _formulario(request)

    def mutacao(doc: dict) -> None:
        grupo = _ache(doc.get("optionGroups", []), grupo_id)
        grupo.setdefault("options", []).append(
            {
                "id": str(uuid4()),
                "itemId": f["item_id"],
                "index": len(grupo["options"]),
                "status": "AVAILABLE",
                "price": _preco(f["preco"]),
            }
        )

    try:
        await catalogo.alterar(session, merchant_id, mutacao)
    except (
        ValidationError,
        catalogo.CatalogoInvalido,
        catalogo.NaoEncontrado,
        ValueError,
        KeyError,
    ) as erro:
        return await _pagina(
            request,
            session,
            merchant_id,
            "optionGroups",
            mensagem="Não salvei a opção.",
            tipo="erro",
            erros=formularios.mensagens(erro)
            if not isinstance(erro, KeyError)
            else [f"campo obrigatório ausente: {erro.args[0]}"],
            status=422,
        )
    return await _pagina(request, session, merchant_id, "optionGroups", mensagem="Opção criada.")


@router.post("/optionGroups/{grupo_id}/opcoes/{opcao_id}/apagar")
async def apagar_opcao(
    request: Request, merchant_id: str, grupo_id: str, opcao_id: str, session: Sessao
) -> Response:
    def mutacao(doc: dict) -> None:
        grupo = _ache(doc.get("optionGroups", []), grupo_id)
        _ache(grupo.get("options", []), opcao_id)  # inexistente: 404, sem gravar nada
        grupo["options"] = [o for o in grupo.get("options", []) if o["id"] != opcao_id]

    try:
        await catalogo.alterar(session, merchant_id, mutacao)
    except catalogo.NaoEncontrado as erro:
        return pagina(request, "erro.html", 404, erro=str(erro))
    except (ValidationError, catalogo.CatalogoInvalido) as erro:
        return await _pagina(
            request,
            session,
            merchant_id,
            "optionGroups",
            mensagem="Não apaguei.",
            tipo="erro",
            erros=formularios.mensagens(erro),
            status=422,
        )
    return await _pagina(request, session, merchant_id, "optionGroups", mensagem="Opção apagada.")
