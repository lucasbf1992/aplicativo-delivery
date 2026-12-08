"""Restaurantes do /admin (T8.12–T8.17): lista e cadastro, detalhe com abas HTMX, chave de API,
serviços e horários, importação de JSON Open Delivery e apagar com confirmação na tela.

Usa app/services/catalogo.py e importacao.py. A chave e o client_secret nunca voltam à tela.
"""

import json
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.models.integration import IntegrationRow, MerchantIntegrationRow
from app.schemas.erp.merchant import MerchantNovo
from app.schemas.opendelivery import merchant as od
from app.services import catalogo, importacao, integracao, pedidos
from app.web import formularios
from app.web.acesso import DEPENDENCIAS_PROTEGIDAS
from app.web.templating import pagina

router = APIRouter(
    prefix="/admin/restaurantes", include_in_schema=False, dependencies=DEPENDENCIAS_PROTEGIDAS
)
Sessao = Annotated[AsyncSession, Depends(get_session)]

ABAS = ("dados", "servicos", "cardapio", "integracoes")
SERVICOS = ("DELIVERY", "TAKEOUT", "INDOOR")
STATUS = ("AVAILABLE", "UNAVAILABLE")
DIAS = ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY")
LOGO_PADRAO = "https://picsum.photos/seed/logo/256/256"
OBRIGATORIOS_NO_CADASTRO = (
    ("nome", "Nome"),
    ("documento", "CNPJ"),
    ("telefone", "Telefone"),
    ("cep", "CEP"),
    ("uf", "UF"),
    ("cidade", "Cidade"),
    ("bairro", "Bairro"),
    ("rua", "Rua"),
    ("numero", "Número"),
)


def _basic_info(f: dict[str, str], categorias: list[str]) -> dict:
    """basicInfo completo a partir dos campos do formulário (o schema exige todos)."""
    return {
        "name": f["nome"],
        "document": f["documento"],
        "corporateName": f.get("razao") or f["nome"],
        "description": f.get("descricao", ""),
        "averagePreparationTime": 30,
        "minOrderValue": {"value": 0, "currency": "BRL"},
        "merchantType": "RESTAURANT",
        "merchantCategories": categorias,
        "address": {
            "country": "BR",
            "state": f["uf"],
            "city": f["cidade"],
            "district": f["bairro"],
            "street": f["rua"],
            "number": f["numero"],
            "postalCode": f["cep"],
            "complement": "",
            "latitude": formularios.numero(f.get("latitude") or "-23.561414", "latitude"),
            "longitude": formularios.numero(f.get("longitude") or "-46.655881", "longitude"),
        },
        "contactEmails": [f["email"]] if f.get("email") else [],
        "contactPhones": {"commercialNumber": f["telefone"]},
        "logoImage": {"URL": formularios.url_http(f.get("logo", ""), "logo") or LOGO_PADRAO},
    }


async def _doc(session: AsyncSession, merchant_id: str) -> dict:
    return (await catalogo.ler(session, merchant_id)).to_od()


async def _vinculos(session: AsyncSession, merchant_id: str) -> list[MerchantIntegrationRow]:
    return list(
        (
            await session.scalars(
                select(MerchantIntegrationRow)
                .where(MerchantIntegrationRow.merchant_id == merchant_id)
                .order_by(MerchantIntegrationRow.criado_em)
            )
        ).all()
    )


async def renderizar_aba(
    request: Request,
    session: AsyncSession,
    merchant_id: str,
    aba: str,
    mensagem: str | None = None,
    tipo: str = "ok",
    erros: list[str] | None = None,
    chave: str | None = None,
    status: int = 200,
) -> Response:
    """Fragmento de uma aba. As ações de cada aba voltam a renderizar a própria aba."""
    contexto: dict = {
        "merchant_id": merchant_id,
        "mensagem": mensagem,
        "tipo": tipo,
        "erros": erros or [],
        "chave": chave,
        "aba": aba,
    }
    if aba == "dados":
        doc = await _doc(session, merchant_id)
        contexto["bi"] = doc["basicInfo"]
        contexto["status_atual"] = doc["status"]
        contexto["status_opcoes"] = STATUS
    elif aba == "servicos":
        doc = await _doc(session, merchant_id)
        contexto.update(
            servicos=doc.get("services", []),
            menus=doc.get("menus", []),
            servico_opcoes=SERVICOS,
            status_opcoes=STATUS,
            dias=DIAS,
        )
    elif aba == "integracoes":
        contexto.update(
            vinculos=await _vinculos(session, merchant_id),
            integracoes=list(
                (await session.scalars(select(IntegrationRow).order_by(IntegrationRow.nome))).all()
            ),
        )
    return pagina(request, f"restaurantes/_{aba}.html", status, **contexto)


async def _recusado(
    request: Request, session: AsyncSession, merchant_id: str, aba: str, erros: list[str]
) -> Response:
    """Aba volta com os erros do formulário (422). Restaurante inexistente vira 404."""
    try:
        return await renderizar_aba(
            request, session, merchant_id, aba, "Não salvei.", "erro", erros, status=422
        )
    except catalogo.NaoEncontrado:
        return _nao_achado(request, merchant_id)


def _nao_achado(request: Request, merchant_id: str) -> Response:
    return pagina(request, "erro.html", 404, erro=f"Restaurante {merchant_id} não existe.")


# ----------------------------------------------------------------- lista, cadastro e importação


@router.get("")
async def lista(request: Request, session: Sessao) -> Response:
    restaurantes = await catalogo.listar(session)
    return pagina(request, "restaurantes/lista.html", restaurantes=restaurantes)


@router.get("/novo")
async def novo_pagina(request: Request) -> Response:
    return pagina(request, "restaurantes/novo.html", status_opcoes=STATUS, erros=[], f={})


@router.post("/novo")
async def novo(request: Request, session: Sessao) -> Response:
    f = await formularios.campos(request)
    categorias = [c.strip() for c in f.get("categorias", "").split(",") if c.strip()]
    faltando = [
        rotulo for chave, rotulo in OBRIGATORIOS_NO_CADASTRO if not (f.get(chave) or "").strip()
    ]
    if faltando:
        erros = [f"{rotulo}: campo obrigatório" for rotulo in faltando]
        return pagina(
            request, "restaurantes/novo.html", 422, status_opcoes=STATUS, erros=erros, f=f
        )
    try:
        corpo = MerchantNovo.model_validate(
            {
                "status": f.get("status", "AVAILABLE"),
                "TTL": 3600,
                "basicInfo": _basic_info(f, categorias),
            }
        )
        doc = catalogo.documento_novo(corpo)
        chave = await catalogo.criar(session, doc)
    except (
        ValidationError,
        catalogo.CatalogoInvalido,
        catalogo.Conflito,
        KeyError,
        ValueError,
    ) as erro:
        erros = (
            formularios.mensagens(erro)
            if not isinstance(erro, KeyError)
            else [f"campo obrigatório ausente: {erro.args[0]}"]
        )
        return pagina(
            request, "restaurantes/novo.html", 422, status_opcoes=STATUS, erros=erros, f=f
        )
    return pagina(
        request, "restaurantes/criado.html", merchant_id=doc.id, nome=f["nome"], chave=chave
    )


@router.get("/importar")
async def importar_pagina(request: Request) -> Response:
    return pagina(request, "restaurantes/importar.html", erros=[], resultado=None)


@router.post("/importar")
async def importar(request: Request, background: BackgroundTasks, session: Sessao) -> Response:
    """Importa um merchant no formato Open Delivery (texto colado ou arquivo .json)."""
    formulario = await request.form()
    arquivo = formulario.get("arquivo")
    texto = (
        formulario.get("json", "")
        if not hasattr(arquivo, "read")
        else ((await arquivo.read()).decode("utf-8", errors="replace"))
    )
    try:
        doc = od.Merchant.model_validate(json.loads(texto or "null"))
        resultado = await importacao.importar_merchant(session, doc)
    except (
        json.JSONDecodeError,
        ValueError,
        ValidationError,
        catalogo.CatalogoInvalido,
        catalogo.Conflito,
    ) as erro:
        erros = (
            ["o texto não é um JSON válido"]
            if isinstance(erro, json.JSONDecodeError)
            else formularios.mensagens(erro)
        )
        return pagina(request, "restaurantes/importar.html", 422, erros=erros, resultado=None)
    background.add_task(
        integracao.notificar_cardapio_em_segundo_plano,
        request.app.state.db.sessionmaker,
        request.app.state.http,
        resultado.merchant_id,
    )
    return pagina(
        request,
        "restaurantes/importar.html",
        erros=[],
        resultado={
            "merchant_id": resultado.merchant_id,
            "criado": resultado.criado,
            "chave": resultado.api_key,
        },
    )


# ----------------------------------------------------------------- detalhe e abas


@router.get("/{merchant_id}")
async def detalhe(request: Request, merchant_id: str, session: Sessao) -> Response:
    try:
        doc = await _doc(session, merchant_id)
    except catalogo.NaoEncontrado:
        return _nao_achado(request, merchant_id)
    return pagina(
        request,
        "restaurantes/detalhe.html",
        merchant_id=merchant_id,
        nome=doc["basicInfo"]["name"],
        abas=ABAS,
        aba_inicial="dados",
    )


@router.get("/{merchant_id}/aba/{aba}")
async def aba(request: Request, merchant_id: str, aba: str, session: Sessao) -> Response:
    if aba not in ABAS:
        return pagina(request, "erro.html", 404, erro="Aba desconhecida.")
    try:
        return await renderizar_aba(request, session, merchant_id, aba)
    except catalogo.NaoEncontrado:
        return _nao_achado(request, merchant_id)


@router.post("/{merchant_id}/dados")
async def salvar_dados(request: Request, merchant_id: str, session: Sessao) -> Response:
    f = await formularios.campos(request)
    if erros := formularios.faltando(f, "nome", "telefone", "status"):
        return await _recusado(request, session, merchant_id, "dados", erros)

    def mutacao(doc: dict) -> None:
        bi = doc["basicInfo"]
        bi["name"] = f["nome"]
        bi["description"] = f.get("descricao", "")
        bi["contactPhones"]["commercialNumber"] = f["telefone"]
        bi["contactEmails"] = [f["email"]] if f.get("email") else []
        doc["status"] = f["status"]

    try:
        await catalogo.alterar(session, merchant_id, mutacao)
    except catalogo.NaoEncontrado:
        return _nao_achado(request, merchant_id)
    except (ValidationError, catalogo.CatalogoInvalido) as erro:
        return await _recusado(request, session, merchant_id, "dados", formularios.mensagens(erro))
    return await renderizar_aba(request, session, merchant_id, "dados", "Dados salvos.")


@router.post("/{merchant_id}/chave")
async def trocar_chave(request: Request, merchant_id: str, session: Sessao) -> Response:
    """Gera nova API key. A chave aparece só nesta resposta; o banco guarda o hash."""
    try:
        chave = await catalogo.rotacionar_chave(session, merchant_id)
    except catalogo.NaoEncontrado:
        return _nao_achado(request, merchant_id)
    return await renderizar_aba(
        request,
        session,
        merchant_id,
        "dados",
        "Chave trocada. A anterior não funciona mais. Copie a nova agora: ela não aparece de novo.",
        chave=chave,
    )


@router.get("/{merchant_id}/apagar")
async def apagar_pagina(request: Request, merchant_id: str, session: Sessao) -> Response:
    """Confirmação na própria tela: o botão de apagar só existe aqui."""
    try:
        doc = await _doc(session, merchant_id)
    except catalogo.NaoEncontrado:
        return _nao_achado(request, merchant_id)
    ids = [v.id for v in await _vinculos(session, merchant_id)]
    pedidos_n, eventos_n = await pedidos.contar_do_vinculo(session, ids)
    return pagina(
        request,
        "restaurantes/apagar.html",
        merchant_id=merchant_id,
        nome=doc["basicInfo"]["name"],
        pedidos=pedidos_n,
        eventos=eventos_n,
    )


@router.post("/{merchant_id}/apagar")
async def apagar(request: Request, merchant_id: str, session: Sessao) -> Response:
    try:
        await catalogo.remover(session, merchant_id)
    except catalogo.NaoEncontrado:
        return _nao_achado(request, merchant_id)
    return RedirectResponse("/admin/restaurantes", status_code=303)


# ----------------------------------------------------------------- serviços e horários


def _servico(f: dict[str, str], dias: list[str], endereco: dict, raio: int | None) -> dict:
    servico = {
        "id": str(uuid4()),
        "status": f.get("status", "AVAILABLE"),
        "serviceType": f["tipo"],
        "menuId": f["menu_id"],
        "serviceHours": {
            "id": str(uuid4()),
            "weekHours": [
                {
                    "dayOfWeek": dias,
                    "timePeriods": {
                        "startTime": formularios.hora(f["inicio"]),
                        "endTime": formularios.hora(f["fim"]),
                    },
                }
            ],
        },
    }
    if f["tipo"] == "DELIVERY":
        # Área circular: centro no endereço do restaurante, raio em metros (spec 1.7.1, GeoRadius).
        servico["serviceArea"] = {
            "id": str(uuid4()),
            "geoRadius": {
                "geoMidpointLatitude": endereco["latitude"],
                "geoMidpointLongitude": endereco["longitude"],
                "radius": [{"size": raio}],
            },
        }
    return servico


@router.post("/{merchant_id}/servicos")
async def criar_servico(request: Request, merchant_id: str, session: Sessao) -> Response:
    f = await formularios.campos(request)
    dias = await formularios.listas(request, "dias")
    if erros := formularios.faltando(f, "tipo", "menu_id", "inicio", "fim"):
        return await _recusado(request, session, merchant_id, "servicos", erros)
    raio = None
    if f["tipo"] == "DELIVERY":
        if erros := formularios.faltando(f, "raio"):
            return await _recusado(request, session, merchant_id, "servicos", erros)
        try:
            raio = formularios.inteiro_positivo(f["raio"], "raio de entrega (m)")
        except ValueError as erro:
            return await _recusado(request, session, merchant_id, "servicos", [str(erro)])

    def mutacao(doc: dict) -> None:
        endereco = doc["basicInfo"]["address"]
        doc.setdefault("services", []).append(_servico(f, dias, endereco, raio))

    return await _acao_servicos(request, session, merchant_id, mutacao, "Serviço criado.")


@router.post("/{merchant_id}/servicos/{servico_id}/horarios")
async def trocar_horarios(
    request: Request, merchant_id: str, servico_id: str, session: Sessao
) -> Response:
    f = await formularios.campos(request)
    dias = await formularios.listas(request, "dias")
    if erros := formularios.faltando(f, "inicio", "fim"):
        return await _recusado(request, session, merchant_id, "servicos", erros)

    def mutacao(doc: dict) -> None:
        for servico in doc.get("services", []):
            if servico["id"] == servico_id:
                servico["serviceHours"]["weekHours"] = [
                    {
                        "dayOfWeek": dias,
                        "timePeriods": {
                            "startTime": formularios.hora(f["inicio"]),
                            "endTime": formularios.hora(f["fim"]),
                        },
                    }
                ]
                return
        raise catalogo.NaoEncontrado(f"serviço {servico_id} não existe")

    return await _acao_servicos(request, session, merchant_id, mutacao, "Horários trocados.")


@router.post("/{merchant_id}/servicos/{servico_id}/apagar")
async def apagar_servico(
    request: Request, merchant_id: str, servico_id: str, session: Sessao
) -> Response:
    def mutacao(doc: dict) -> None:
        doc["services"] = [s for s in doc.get("services", []) if s["id"] != servico_id]

    return await _acao_servicos(request, session, merchant_id, mutacao, "Serviço apagado.")


async def _acao_servicos(
    request: Request, session: AsyncSession, merchant_id: str, mutacao, sucesso: str
) -> Response:
    try:
        await catalogo.alterar(session, merchant_id, mutacao)
    except catalogo.NaoEncontrado:
        return _nao_achado(request, merchant_id)
    except (ValidationError, catalogo.CatalogoInvalido) as erro:
        return await _recusado(
            request, session, merchant_id, "servicos", formularios.mensagens(erro)
        )
    return await renderizar_aba(request, session, merchant_id, "servicos", sucesso)
