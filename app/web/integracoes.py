"""Integrações com OAs no /admin (T8.24–T8.26): lista e formulários das OAs; vincular um restaurante
a uma OA (client_secret só entra, nunca volta à tela); refazer onboarding, avisar cardápio, ver
status e desvincular. Vínculos com falha aparecem destacados na aba Integrações do restaurante.
"""

from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.integrations.oa_client import OAErro
from app.models.integration import IntegrationRow, MerchantIntegrationRow
from app.services import catalogo, integracao, pedidos
from app.web import formularios
from app.web.acesso import DEPENDENCIAS_PROTEGIDAS
from app.web.restaurantes import renderizar_aba
from app.web.templating import pagina

router = APIRouter(
    prefix="/admin/integracoes", include_in_schema=False, dependencies=DEPENDENCIAS_PROTEGIDAS
)
# Ações de vínculo ficam na aba Integrações do restaurante.
vinculos = APIRouter(
    prefix="/admin/restaurantes/{merchant_id}/vinculos",
    include_in_schema=False,
    dependencies=DEPENDENCIAS_PROTEGIDAS,
)
Sessao = Annotated[AsyncSession, Depends(get_session)]


def _dados_da_oa(f: dict[str, str]) -> dict:
    """Campos de uma OA a partir do formulário. base_url sem barra no fim, como na API."""
    return {
        "nome": f["nome"].strip(),
        "base_url": f["base_url"].strip().rstrip("/"),
        "app_id": f["app_id"].strip(),
        "polling_ativo": f.get("polling") == "on",
    }


def _valida_oa(dados: dict) -> None:
    if not dados["nome"] or not dados["app_id"]:
        raise ValueError("nome e app_id são obrigatórios")
    if not dados["base_url"].startswith(("http://", "https://")):
        raise ValueError("a URL da OA precisa começar com http:// ou https://")


async def _pagina_lista(request: Request, session: AsyncSession, **contexto) -> Response:
    linhas = (await session.scalars(select(IntegrationRow).order_by(IntegrationRow.nome))).all()
    return pagina(request, "integracoes/lista.html", integracoes=linhas, **contexto)


@router.get("")
async def lista(request: Request, session: Sessao) -> Response:
    return await _pagina_lista(request, session, f={}, erros=[])


@router.post("")
async def criar(request: Request, session: Sessao) -> Response:
    f = await formularios.campos(request)
    try:
        dados = _dados_da_oa(f)
        _valida_oa(dados)
    except ValueError as erro:
        return await _pagina_lista(request, session, f=f, erros=[str(erro)], status=422)
    agora = integracao.agora()
    session.add(IntegrationRow(id=str(uuid4()), criado_em=agora, atualizado_em=agora, **dados))
    await session.commit()
    return RedirectResponse("/admin/integracoes", status_code=303)


async def _ache(session: AsyncSession, integracao_id: str) -> IntegrationRow | None:
    return await session.get(IntegrationRow, integracao_id)


@router.get("/{integracao_id}")
async def editar_pagina(request: Request, integracao_id: str, session: Sessao) -> Response:
    linha = await _ache(session, integracao_id)
    if linha is None:
        return pagina(request, "erro.html", 404, erro="OA não encontrada.")
    return pagina(request, "integracoes/editar.html", oa=linha, erros=[], f={})


@router.post("/{integracao_id}")
async def editar(request: Request, integracao_id: str, session: Sessao) -> Response:
    linha = await _ache(session, integracao_id)
    if linha is None:
        return pagina(request, "erro.html", 404, erro="OA não encontrada.")
    f = await formularios.campos(request)
    try:
        dados = _dados_da_oa(f)
        _valida_oa(dados)
    except ValueError as erro:
        return pagina(request, "integracoes/editar.html", 422, oa=linha, erros=[str(erro)], f=f)
    for chave, valor in dados.items():
        setattr(linha, chave, valor)
    linha.atualizado_em = integracao.agora()
    await session.commit()
    return RedirectResponse("/admin/integracoes", status_code=303)


@router.get("/{integracao_id}/apagar")
async def apagar_pagina(request: Request, integracao_id: str, session: Sessao) -> Response:
    linha = await _ache(session, integracao_id)
    if linha is None:
        return pagina(request, "erro.html", 404, erro="OA não encontrada.")
    ids = (
        await session.scalars(
            select(MerchantIntegrationRow.id).where(
                MerchantIntegrationRow.integration_id == integracao_id
            )
        )
    ).all()
    pedidos_n, eventos_n = await pedidos.contar_do_vinculo(session, list(ids))
    return pagina(
        request,
        "integracoes/apagar.html",
        oa=linha,
        vinculos=len(ids),
        pedidos=pedidos_n,
        eventos=eventos_n,
    )


@router.post("/{integracao_id}/apagar")
async def apagar(request: Request, integracao_id: str, session: Sessao) -> Response:
    linha = await _ache(session, integracao_id)
    if linha is None:
        return pagina(request, "erro.html", 404, erro="OA não encontrada.")
    await session.delete(linha)  # os vínculos saem junto (ON DELETE CASCADE)
    await session.commit()
    return RedirectResponse("/admin/integracoes", status_code=303)


# ----------------------------------------------------------------- vínculos (aba do restaurante)


async def _voltar(request: Request, session: AsyncSession, merchant_id: str, **kw) -> Response:
    return await renderizar_aba(request, session, merchant_id, "integracoes", **kw)


@vinculos.post("")
async def vincular(request: Request, merchant_id: str, session: Sessao) -> Response:
    """Vincula à OA com as credenciais dela e faz o onboarding. O secret não volta à tela."""
    f = await formularios.campos(request)
    try:
        vinculo_id = await _criar_vinculo(session, merchant_id, f)
    except (ValueError, catalogo.NaoEncontrado, catalogo.Conflito, ValidationError) as erro:
        return await _voltar(request, session, merchant_id, mensagem=str(erro), tipo="erro")
    await integracao.enviar_onboarding(
        request.app.state.db.sessionmaker,
        request.app.state.http,
        request.app.state.settings.public_base_url,
        vinculo_id,
    )
    return await _voltar(
        request, session, merchant_id, mensagem="Vinculado. Veja o onboarding abaixo."
    )


async def _criar_vinculo(session: AsyncSession, merchant_id: str, f: dict[str, str]) -> str:
    if await session.get(IntegrationRow, f.get("integration_id", "")) is None:
        raise ValueError("escolha uma OA cadastrada")
    client_id = f.get("client_id", "").strip()
    client_secret = f.get("client_secret", "")
    if not client_id or not client_secret:
        raise ValueError("client_id e client_secret são obrigatórios (dados pela OA)")
    return await integracao.criar_vinculo(
        session, merchant_id, f["integration_id"], client_id, client_secret
    )


async def _vinculo(session: AsyncSession, merchant_id: str, vinculo_id: str):
    vinculo = await session.get(MerchantIntegrationRow, vinculo_id)
    if vinculo is None or vinculo.merchant_id != merchant_id:
        return None
    return vinculo


@vinculos.post("/{vinculo_id}/onboarding")
async def refazer_onboarding(
    request: Request, merchant_id: str, vinculo_id: str, session: Sessao
) -> Response:
    if await _vinculo(session, merchant_id, vinculo_id) is None:
        return await _voltar(
            request, session, merchant_id, mensagem="Vínculo não existe.", tipo="erro"
        )
    await integracao.enviar_onboarding(
        request.app.state.db.sessionmaker,
        request.app.state.http,
        request.app.state.settings.public_base_url,
        vinculo_id,
    )
    return await _voltar(
        request, session, merchant_id, mensagem="Onboarding refeito. Confira o resultado."
    )


@vinculos.post("/{vinculo_id}/cardapio")
async def avisar_cardapio(
    request: Request, merchant_id: str, vinculo_id: str, session: Sessao
) -> Response:
    if await _vinculo(session, merchant_id, vinculo_id) is None:
        return await _voltar(
            request, session, merchant_id, mensagem="Vínculo não existe.", tipo="erro"
        )
    await integracao.notificar_cardapio(
        request.app.state.db.sessionmaker, request.app.state.http, merchant_id, vinculo_id
    )
    return await _voltar(request, session, merchant_id, mensagem="Aviso de cardápio enviado.")


@vinculos.post("/{vinculo_id}/status")
async def ver_status(
    request: Request, merchant_id: str, vinculo_id: str, session: Sessao
) -> Response:
    if await _vinculo(session, merchant_id, vinculo_id) is None:
        return await _voltar(
            request, session, merchant_id, mensagem="Vínculo não existe.", tipo="erro"
        )
    try:
        status = await integracao.consultar_status(
            request.app.state.db.sessionmaker, request.app.state.http, vinculo_id
        )
    except OAErro as erro:
        return await _voltar(
            request, session, merchant_id, mensagem=f"A OA não respondeu: {erro}", tipo="erro"
        )
    dados = status.to_od()
    detalhe = f" ({dados['moreInfo']})" if dados.get("moreInfo") else ""
    return await _voltar(
        request, session, merchant_id, mensagem=f"Status na OA: {dados['status']}{detalhe}"
    )


@vinculos.get("/{vinculo_id}/apagar")
async def desvincular_pagina(
    request: Request, merchant_id: str, vinculo_id: str, session: Sessao
) -> Response:
    """Confirmação do desvínculo, no lugar da aba. O botão Desvincular só abre esta tela."""
    vinculo = await _vinculo(session, merchant_id, vinculo_id)
    if vinculo is None:
        return await _voltar(
            request, session, merchant_id, mensagem="Vínculo não existe.", tipo="erro"
        )
    oa = await session.get(IntegrationRow, vinculo.integration_id)
    pedidos_n, eventos_n = await pedidos.contar_do_vinculo(session, [vinculo_id])
    return pagina(
        request,
        "integracoes/desvincular.html",
        merchant_id=merchant_id,
        vinculo_id=vinculo_id,
        oa_nome=oa.nome if oa else vinculo.integration_id,
        pedidos=pedidos_n,
        eventos=eventos_n,
    )


@vinculos.post("/{vinculo_id}/apagar")
async def desvincular(
    request: Request, merchant_id: str, vinculo_id: str, session: Sessao
) -> Response:
    """Remove o vínculo no ERP e os pedidos e eventos dele. Não avisa a OA."""
    vinculo = await _vinculo(session, merchant_id, vinculo_id)
    if vinculo is None:
        return await _voltar(
            request, session, merchant_id, mensagem="Vínculo não existe.", tipo="erro"
        )
    pedidos_n, eventos_n = await pedidos.contar_do_vinculo(session, [vinculo_id])
    await session.delete(vinculo)  # pedidos e eventos saem junto (ON DELETE CASCADE)
    await session.commit()
    return await _voltar(
        request,
        session,
        merchant_id,
        mensagem=(
            f"Vínculo removido no ERP. Apagados: {pedidos_n} pedido(s) e {eventos_n} evento(s)."
        ),
    )
