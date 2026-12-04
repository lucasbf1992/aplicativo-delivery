"""Rotas ERP de integrações com OAs, vínculos merchant × OA e chamadas à OA.

Sem autenticação de usuário, como o restante do /erp (ver README). O `client_secret` é recebido
e guardado, mas nunca devolvido.
"""

from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.integrations.oa_client import OAErro
from app.models.integration import IntegrationRow, MerchantIntegrationRow
from app.schemas.erp.integracao import IntegracaoDados, VinculoNovo
from app.services import catalogo, integracao

router = APIRouter(prefix="/erp", tags=["erp-integracoes"])

Sessao = Annotated[AsyncSession, Depends(get_session)]


def _agora():
    return integracao.agora()


async def _executar(operacao):
    try:
        return await operacao
    except catalogo.NaoEncontrado as e:
        raise HTTPException(404, str(e)) from e
    except catalogo.Conflito as e:
        raise HTTPException(409, str(e)) from e


async def _integracao_ou_404(session: AsyncSession, integracao_id: str) -> IntegrationRow:
    linha = await session.get(IntegrationRow, integracao_id)
    if linha is None:
        raise HTTPException(404, f"integração {integracao_id} não existe")
    return linha


# ---------------------------------------------------------------- integrações (OAs)


@router.post("/integrations", status_code=201)
async def criar_integracao(corpo: IntegracaoDados, session: Sessao) -> dict:
    agora = _agora()
    linha = IntegrationRow(
        id=str(uuid4()),
        nome=corpo.nome,
        base_url=corpo.base_url.rstrip("/"),
        app_id=corpo.app_id,
        polling_ativo=corpo.polling_ativo,
        criado_em=agora,
        atualizado_em=agora,
    )
    session.add(linha)
    await session.commit()
    return integracao.integracao_api(linha)


@router.get("/integrations")
async def listar_integracoes(session: Sessao) -> list[dict]:
    linhas = (await session.scalars(select(IntegrationRow).order_by(IntegrationRow.nome))).all()
    return [integracao.integracao_api(linha) for linha in linhas]


@router.get("/integrations/{integracao_id}")
async def ler_integracao(integracao_id: str, session: Sessao) -> dict:
    return integracao.integracao_api(await _integracao_ou_404(session, integracao_id))


@router.put("/integrations/{integracao_id}")
async def atualizar_integracao(integracao_id: str, corpo: IntegracaoDados, session: Sessao) -> dict:
    linha = await _integracao_ou_404(session, integracao_id)
    linha.nome = corpo.nome
    linha.base_url = corpo.base_url.rstrip("/")
    linha.app_id = corpo.app_id
    linha.polling_ativo = corpo.polling_ativo
    linha.atualizado_em = _agora()
    await session.commit()
    return integracao.integracao_api(linha)


@router.delete("/integrations/{integracao_id}", status_code=204)
async def apagar_integracao(integracao_id: str, session: Sessao) -> Response:
    linha = await _integracao_ou_404(session, integracao_id)
    await session.delete(linha)  # os vínculos saem junto (ON DELETE CASCADE)
    await session.commit()
    return Response(status_code=204)


# ---------------------------------------------------------------- vínculos merchant × OA


async def _vinculo_ou_404(session: AsyncSession, merchant_id: str, vinculo_id: str):
    vinculo = await session.get(MerchantIntegrationRow, vinculo_id)
    if vinculo is None or vinculo.merchant_id != merchant_id:
        raise HTTPException(404, f"vínculo {vinculo_id} não existe para o merchant")
    return vinculo


@router.post("/merchants/{merchant_id}/integrations", status_code=201)
async def vincular(merchant_id: str, corpo: VinculoNovo, request: Request, session: Sessao) -> dict:
    """Vincula o merchant à OA e faz o onboarding. Se a OA falhar, o vínculo fica FALHOU e
    pode ser refeito em POST .../integrations/{id}/onboarding."""
    await _integracao_ou_404(session, corpo.integration_id)
    vinculo_id = await _executar(
        integracao.criar_vinculo(
            session,
            merchant_id,
            corpo.integration_id,
            corpo.client_id,
            corpo.client_secret,
        )
    )
    await integracao.enviar_onboarding(
        request.app.state.db.sessionmaker,
        request.app.state.http,
        request.app.state.settings.public_base_url,
        vinculo_id,
    )
    return await integracao.ver_vinculo(request.app.state.db.sessionmaker, vinculo_id)


@router.get("/merchants/{merchant_id}/integrations")
async def listar_vinculos(merchant_id: str, session: Sessao) -> list[dict]:
    linhas = (
        await session.scalars(
            select(MerchantIntegrationRow)
            .where(MerchantIntegrationRow.merchant_id == merchant_id)
            .order_by(MerchantIntegrationRow.criado_em)
        )
    ).all()
    return [integracao.vinculo_api(linha) for linha in linhas]


@router.get("/merchants/{merchant_id}/integrations/{vinculo_id}")
async def ler_vinculo(merchant_id: str, vinculo_id: str, request: Request, session: Sessao) -> dict:
    await _vinculo_ou_404(session, merchant_id, vinculo_id)
    return await integracao.ver_vinculo(request.app.state.db.sessionmaker, vinculo_id)


@router.delete("/merchants/{merchant_id}/integrations/{vinculo_id}", status_code=204)
async def desvincular(merchant_id: str, vinculo_id: str, session: Sessao) -> Response:
    """Remove o vínculo no ERP. Não avisa a OA: quem cuida disso é o cadastro na OA."""
    vinculo = await _vinculo_ou_404(session, merchant_id, vinculo_id)
    await session.delete(vinculo)
    await session.commit()
    return Response(status_code=204)


@router.post("/merchants/{merchant_id}/integrations/{vinculo_id}/onboarding")
async def refazer_onboarding(
    merchant_id: str, vinculo_id: str, request: Request, session: Sessao
) -> dict:
    await _vinculo_ou_404(session, merchant_id, vinculo_id)
    await integracao.enviar_onboarding(
        request.app.state.db.sessionmaker,
        request.app.state.http,
        request.app.state.settings.public_base_url,
        vinculo_id,
    )
    return await integracao.ver_vinculo(request.app.state.db.sessionmaker, vinculo_id)


@router.post("/merchants/{merchant_id}/integrations/{vinculo_id}/cardapio")
async def avisar_cardapio(
    merchant_id: str, vinculo_id: str, request: Request, session: Sessao
) -> dict:
    """Reenvia o aviso de cardápio (menuUpdated) para esta OA, de forma síncrona."""
    await _vinculo_ou_404(session, merchant_id, vinculo_id)
    await integracao.notificar_cardapio(
        request.app.state.db.sessionmaker,
        request.app.state.http,
        merchant_id,
        vinculo_id,
    )
    return await integracao.ver_vinculo(request.app.state.db.sessionmaker, vinculo_id)


@router.get("/merchants/{merchant_id}/integrations/{vinculo_id}/status")
async def status_na_oa(
    merchant_id: str, vinculo_id: str, request: Request, session: Sessao
) -> dict:
    """GET /v1/merchantStatus na OA. Se a OA não responder, devolve 502 e o erro fica no vínculo."""
    await _vinculo_ou_404(session, merchant_id, vinculo_id)
    try:
        status = await integracao.consultar_status(
            request.app.state.db.sessionmaker, request.app.state.http, vinculo_id
        )
    except OAErro as e:
        raise HTTPException(502, f"a OA não respondeu como esperado: {e}") from e
    return status.to_od()
