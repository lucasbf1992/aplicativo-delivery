"""Acesso ao /admin: login de usuário e senha, sessão em memória com cookie HttpOnly/SameSite=Lax,
e verificação de origem nas requisições que alteram dados.

Sem ADMIN_USUARIO e ADMIN_SENHA_HASH configurados, o /admin não abre: mostra o que falta.
"""

import hmac
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request

from app.core.config import Settings
from app.core.senha import verificar_senha

COOKIE = "admin_sessao"
DURACAO = timedelta(hours=8)
METODOS_SEGUROS = ("GET", "HEAD", "OPTIONS")


class NaoLogado(Exception):
    """Página do /admin pedida sem sessão: redireciona para o login."""


class AdminNaoConfigurado(Exception):
    """Faltam variáveis de acesso ao /admin: a página mostra quais são."""

    def __init__(self, faltando: list[str]) -> None:
        super().__init__(", ".join(faltando))
        self.faltando = faltando


def configuracao_faltando(settings: Settings) -> list[str]:
    faltando = []
    if not settings.admin_usuario:
        faltando.append("ADMIN_USUARIO")
    if not settings.admin_senha_hash:
        faltando.append("ADMIN_SENHA_HASH")
    return faltando


def conferir_login(settings: Settings, usuario: str, senha: str) -> bool:
    # Os dois lados são sempre calculados, para não revelar qual deles estava errado.
    usuario_ok = hmac.compare_digest(usuario.encode(), (settings.admin_usuario or "").encode())
    senha_ok = verificar_senha(senha, settings.admin_senha_hash)
    return usuario_ok and senha_ok


def abrir_sessao(request: Request) -> str:
    sessoes = request.app.state.sessoes
    agora = datetime.now(UTC)
    for vencido in [t for t, expira in sessoes.items() if expira < agora]:
        del sessoes[vencido]
    token = secrets.token_urlsafe(32)
    sessoes[token] = agora + DURACAO
    return token


def fechar_sessao(request: Request) -> None:
    token = request.cookies.get(COOKIE)
    if token:
        request.app.state.sessoes.pop(token, None)


def _sessao_valida(request: Request) -> bool:
    token = request.cookies.get(COOKIE)
    expira = request.app.state.sessoes.get(token) if token else None
    if expira is None:
        return False
    if expira < datetime.now(UTC):
        request.app.state.sessoes.pop(token, None)
        return False
    return True


def exigir_login(request: Request) -> None:
    """Dependência das páginas do /admin (exceto login e logout)."""
    if configuracao_faltando(request.app.state.settings):
        raise AdminNaoConfigurado(configuracao_faltando(request.app.state.settings))
    if not _sessao_valida(request):
        raise NaoLogado()


def verificar_origem(request: Request) -> None:
    """CSRF: o cookie é SameSite=Lax, e além disso um POST de outra origem é recusado."""
    if request.method in METODOS_SEGUROS:
        return
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "requisição de outra origem recusada")
    origem = request.headers.get("origin")
    if origem is None and request.headers.get("referer"):
        partes = urlsplit(request.headers["referer"])
        origem = f"{partes.scheme}://{partes.netloc}"
    if origem is not None and origem != f"{request.url.scheme}://{request.headers.get('host')}":
        raise HTTPException(403, "requisição de outra origem recusada")


# Dependências de toda página do /admin que muda ou mostra dados: sessão válida e origem correta.
DEPENDENCIAS_PROTEGIDAS = [Depends(exigir_login), Depends(verificar_origem)]
