"""Acesso ao /admin e ao /erp (T8.3, T8.28): sem login ou token, nada abre.

Sem configuração, recusa com mensagem clara.
"""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from asgi_lifespan import LifespanManager

from app.core.config import Settings
from app.main import create_app
from tests.conftest import SENHA_ADMIN, TOKEN_ADMIN, USUARIO_ADMIN


@pytest.fixture
async def cliente_admin(erp_app):
    """Cliente sem login e sem token: o que um navegador não logado faz."""
    transport = httpx.ASGITransport(app=erp_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://erp") as client:
        yield client


async def _logar(cliente: httpx.AsyncClient) -> httpx.Response:
    return await cliente.post("/admin/login", data={"usuario": USUARIO_ADMIN, "senha": SENHA_ADMIN})


async def test_admin_sem_sessao_redireciona_para_login(cliente_admin):
    resposta = await cliente_admin.get("/admin", follow_redirects=False)
    assert resposta.status_code == 303
    assert resposta.headers["location"] == "/admin/login"


async def test_login_certo_abre_sessao_com_cookie_seguro(cliente_admin):
    resposta = await _logar(cliente_admin)
    assert resposta.status_code == 303
    cookie = resposta.headers["set-cookie"].lower()
    assert "admin_sessao=" in cookie and "httponly" in cookie and "samesite=lax" in cookie

    painel = await cliente_admin.get("/admin", follow_redirects=False)
    assert painel.status_code == 200  # /admin é o painel inicial, com sessão


async def test_login_errado_nao_abre(cliente_admin):
    resposta = await cliente_admin.post(
        "/admin/login", data={"usuario": USUARIO_ADMIN, "senha": "senha-errada-123"}
    )
    assert resposta.status_code == 401
    assert "Usuário ou senha inválidos" in resposta.text
    assert "set-cookie" not in resposta.headers


async def test_logout_encerra_a_sessao(cliente_admin):
    await _logar(cliente_admin)
    await cliente_admin.post("/admin/logout", follow_redirects=False)
    resposta = await cliente_admin.get("/admin", follow_redirects=False)
    assert resposta.status_code == 303 and resposta.headers["location"] == "/admin/login"


async def test_post_de_outra_origem_e_recusado(cliente_admin):
    resposta = await cliente_admin.post(
        "/admin/login",
        data={"usuario": USUARIO_ADMIN, "senha": SENHA_ADMIN},
        headers={"Origin": "http://site-estranho.example"},
    )
    assert resposta.status_code == 403


async def test_htmx_e_css_servidos_localmente(cliente_admin):
    htmx = await cliente_admin.get("/admin/static/htmx.min.js")
    assert htmx.status_code == 200 and "htmx" in htmx.text
    assert (await cliente_admin.get("/admin/static/admin.css")).status_code == 200


async def test_admin_sem_configuracao_nao_abre(tmp_path):
    app = create_app(
        Settings(
            database_url=f"sqlite+aiosqlite:///{tmp_path}/erp.db",
            polling_enabled=False,
            admin_token=TOKEN_ADMIN,
        )
    )
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://erp") as client:
            login = await client.get("/admin/login")
            assert login.status_code == 503
            assert "ADMIN_USUARIO" in login.text and "ADMIN_SENHA_HASH" in login.text
            assert (
                await client.post("/admin/login", data={"usuario": "x", "senha": "y"})
            ).status_code == 503
            assert (await client.get("/admin", follow_redirects=False)).status_code == 503


async def test_erp_sem_token_ou_com_token_errado_recebe_401(cliente_admin):
    assert (await cliente_admin.get("/erp/orders")).status_code == 401
    errado = await cliente_admin.get(
        "/erp/orders", headers={"Authorization": "Bearer token-errado"}
    )
    assert errado.status_code == 401
    certo = await cliente_admin.get(
        "/erp/orders", headers={"Authorization": f"Bearer {TOKEN_ADMIN}"}
    )
    assert certo.status_code == 200


async def test_erp_sem_token_configurado_recusa_com_503(tmp_path):
    app = create_app(
        Settings(database_url=f"sqlite+aiosqlite:///{tmp_path}/erp.db", polling_enabled=False)
    )
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://erp") as client:
            resposta = await client.get("/erp/orders", headers={"Authorization": "Bearer qualquer"})
            assert resposta.status_code == 503 and "ERP_ADMIN_TOKEN" in resposta.text


async def test_sessao_vencida_redireciona_e_e_removida(admin, erp_app):
    token = admin.cookies.get("admin_sessao")
    assert token in erp_app.state.sessoes
    erp_app.state.sessoes[token] = datetime.now(UTC) - timedelta(seconds=1)
    resposta = await admin.get("/admin", follow_redirects=False)
    assert resposta.status_code == 303 and resposta.headers["location"] == "/admin/login"
    assert token not in erp_app.state.sessoes


async def test_login_limpa_sessoes_vencidas(admin, erp_app):
    erp_app.state.sessoes["vencida-antiga"] = datetime.now(UTC) - timedelta(hours=1)
    await _logar(admin)
    assert "vencida-antiga" not in erp_app.state.sessoes


async def test_atualizacao_htmx_sem_sessao_manda_o_navegador_ao_login(cliente_admin):
    resposta = await cliente_admin.get(
        "/admin/pedidos/tabela", headers={"HX-Request": "true"}, follow_redirects=False
    )
    assert resposta.status_code == 204
    assert resposta.headers["HX-Redirect"] == "/admin/login"
    assert resposta.content == b""
