"""Rotas do /admin: login e logout (públicas) e as páginas protegidas por sessão."""

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from app.web import acesso

DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=DIR / "templates")

# Login e logout: sem sessão, só checam a origem dos POSTs.
publico = APIRouter(
    prefix="/admin", include_in_schema=False, dependencies=[Depends(acesso.verificar_origem)]
)
# Páginas do /admin: exigem sessão e origem válida.
protegido = APIRouter(
    prefix="/admin",
    include_in_schema=False,
    dependencies=[Depends(acesso.exigir_login), Depends(acesso.verificar_origem)],
)


def pagina(
    request: Request, nome: str, status: int = 200, logado: bool = True, **contexto
) -> Response:
    return templates.TemplateResponse(
        request, nome, {"logado": logado, **contexto}, status_code=status
    )


@publico.get("/login")
async def login_pagina(request: Request) -> Response:
    faltando = acesso.configuracao_faltando(request.app.state.settings)
    if faltando:
        return pagina(request, "configuracao.html", 503, logado=False, faltando=faltando)
    return pagina(request, "login.html", logado=False)


@publico.post("/login")
async def login_enviar(
    request: Request,
    usuario: Annotated[str, Form()],
    senha: Annotated[str, Form()],
) -> Response:
    settings = request.app.state.settings
    faltando = acesso.configuracao_faltando(settings)
    if faltando:
        return pagina(request, "configuracao.html", 503, logado=False, faltando=faltando)
    if not acesso.conferir_login(settings, usuario, senha):
        return pagina(request, "login.html", 401, logado=False, erro="Usuário ou senha inválidos.")
    resposta = RedirectResponse("/admin", status_code=303)
    resposta.set_cookie(
        acesso.COOKIE,
        acesso.abrir_sessao(request),
        max_age=int(acesso.DURACAO.total_seconds()),
        httponly=True,
        samesite="lax",
        path="/admin",
    )
    return resposta


@publico.post("/logout")
async def logout(request: Request) -> Response:
    acesso.fechar_sessao(request)
    resposta = RedirectResponse("/admin/login", status_code=303)
    resposta.delete_cookie(acesso.COOKIE, path="/admin")
    return resposta


@protegido.get("")
async def inicio() -> RedirectResponse:
    return RedirectResponse("/admin/pedidos", status_code=303)


def registrar_erros(app) -> None:
    """Sem sessão: vai para o login. Sem configuração: mostra o que falta (503)."""

    @app.exception_handler(acesso.NaoLogado)
    async def _nao_logado(request: Request, exc: acesso.NaoLogado) -> Response:
        return RedirectResponse("/admin/login", status_code=303)

    @app.exception_handler(acesso.AdminNaoConfigurado)
    async def _nao_configurado(request: Request, exc: acesso.AdminNaoConfigurado) -> Response:
        return pagina(request, "configuracao.html", 503, logado=False, faltando=exc.faltando)
