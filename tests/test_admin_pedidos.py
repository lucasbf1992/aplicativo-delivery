"""Faixa de pedidos do /admin (T8.7–T8.11, T8.29): lista, filtros, detalhe, ações e HTMX.

As telas usam os serviços direto; a OA é simulada com respx (oa_mock).
"""

import httpx
import pytest
from asgi_lifespan import LifespanManager

from app.core.config import Settings
from app.main import create_app
from tests.helpers_pedidos import OA, PEDIDO_OA, _cabecalhos, _vinculo

ORDEM = "ord-1"


@pytest.fixture(autouse=True)
def _limpar_itens_da_oa():
    yield
    PEDIDO_OA.pop("items", None)


async def _webhook(erp_client, seed, event_id: str, tipo: str) -> None:
    import json

    corpo = json.dumps(
        {
            "eventId": event_id,
            "eventType": tipo,
            "orderId": ORDEM,
            "orderURL": f"{OA}/v1/orders/{ORDEM}",
            "createdAt": "2026-12-07T13:00:00Z",
        }
    ).encode()
    resposta = await erp_client.post(
        "/v1/newEvent",
        content=corpo,
        headers=_cabecalhos(corpo) | {"X-App-MerchantId": seed["id"]},
    )
    assert resposta.status_code == 200, resposta.text


@pytest.fixture
async def pedido(erp_client, seed, oa_mock):
    """Pedido DELIVERY criado no ERP pelo webhook, como a OA entrega na prática."""
    await _vinculo(erp_client, seed)
    await _webhook(erp_client, seed, "ev-admin-1", "CREATED")
    return ORDEM


async def test_lista_mostra_pedido_recebido(admin, pedido):
    resposta = await admin.get("/admin/pedidos")
    assert resposta.status_code == 200
    assert f'href="/admin/pedidos/{pedido}"' in resposta.text
    assert "CREATED" in resposta.text and "DELIVERY" in resposta.text


async def test_filtro_por_status_e_tipo(admin, pedido):
    assert f"/admin/pedidos/{pedido}" in (await admin.get("/admin/pedidos?status=CREATED")).text
    assert (
        f"/admin/pedidos/{pedido}" not in (await admin.get("/admin/pedidos?status=CONCLUDED")).text
    )
    assert f"/admin/pedidos/{pedido}" not in (await admin.get("/admin/pedidos?tipo=TAKEOUT")).text


async def test_fragmento_do_htmx_nao_repete_o_layout(admin, pedido):
    """A cada 5 s o HTMX troca só a tabela: sem <html> nem menu dentro do fragmento."""
    resposta = await admin.get("/admin/pedidos/tabela", headers={"HX-Request": "true"})
    assert resposta.status_code == 200
    assert "<html" not in resposta.text and f"/admin/pedidos/{pedido}" in resposta.text


async def test_detalhe_mostra_itens_eventos_e_so_acoes_permitidas(admin, pedido):
    resposta = await admin.get(f"/admin/pedidos/{pedido}")
    assert resposta.status_code == 200
    assert "CREATED" in resposta.text  # evento recebido
    assert ">Confirmar<" in resposta.text  # CREATED: confirmar é permitido
    assert ">Entregue<" not in resposta.text  # não dá para entregar sem despachar
    assert ">Despachar<" not in resposta.text


async def test_pedido_inexistente_recebe_404(admin):
    assert (await admin.get("/admin/pedidos/nao-existe")).status_code == 404


async def test_acao_pelo_botao_vai_para_a_oa_e_atualiza_o_painel(admin, pedido, oa_mock):
    rota = oa_mock.post(f"{OA}/v1/orders/{ORDEM}/confirm").mock(
        side_effect=lambda request: (PEDIDO_OA.update(lastEvent="CONFIRMED"), httpx.Response(204))[
            1
        ]
    )
    resposta = await admin.post(
        f"/admin/pedidos/{pedido}/acoes/confirm", headers={"HX-Request": "true"}
    )
    assert resposta.status_code == 200
    assert rota.call_count == 1
    assert "Ação enviada à OA." in resposta.text
    assert ">Confirmar<" not in resposta.text  # já confirmado: some do painel
    assert ">Despachar<" in resposta.text  # DELIVERY já pode ser despachado em CONFIRMED
    assert ">Entregue<" not in resposta.text  # entregar exige despacho antes


async def test_recusa_da_oa_mostra_o_motivo(admin, pedido, oa_mock):
    oa_mock.post(f"{OA}/v1/orders/{ORDEM}/confirm").respond(
        422, json={"title": "pedido já foi cancelado pelo cliente"}
    )
    resposta = await admin.post(f"/admin/pedidos/{pedido}/acoes/confirm")
    assert "A OA recusou Confirmar: pedido já foi cancelado pelo cliente" in resposta.text


async def test_acao_desconhecida_ou_de_outra_origem_e_recusada(admin, pedido):
    assert (await admin.post(f"/admin/pedidos/{pedido}/acoes/cancelar")).status_code == 404
    recusada = await admin.post(
        f"/admin/pedidos/{pedido}/acoes/confirm", headers={"Origin": "http://outro.example"}
    )
    assert recusada.status_code == 403


async def test_html_da_oa_e_escapado(erp_client, seed, oa_mock, admin):
    """Nome de item vindo da OA com HTML não vira código na tela."""
    PEDIDO_OA["items"] = [
        {"id": "i1", "name": "<script>alert(1)</script>", "quantity": 1, "unitPrice": {"value": 1}}
    ]
    await _vinculo(erp_client, seed)
    await _webhook(erp_client, seed, "ev-xss", "CREATED")
    texto = (await admin.get(f"/admin/pedidos/{ORDEM}")).text
    assert "<script>alert(1)</script>" not in texto
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in texto


async def test_sem_login_as_telas_de_pedido_redirecionam(erp_app, pedido):
    transport = httpx.ASGITransport(app=erp_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://erp") as sem_login:
        for url in ("/admin/pedidos", "/admin/pedidos/tabela", f"/admin/pedidos/{pedido}"):
            resposta = await sem_login.get(url, follow_redirects=False)
            assert resposta.status_code == 303, url
            assert resposta.headers["location"] == "/admin/login"
        acao = await sem_login.post(
            f"/admin/pedidos/{pedido}/acoes/confirm", follow_redirects=False
        )
        assert acao.status_code == 303


async def test_admin_sem_configuracao_nao_lista_pedidos(tmp_path):
    app = create_app(
        Settings(database_url=f"sqlite+aiosqlite:///{tmp_path}/erp.db", polling_enabled=False)
    )
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://erp") as cliente:
            assert (await cliente.get("/admin/pedidos")).status_code == 503


def test_dinheiro_formata_reais_com_virgula():
    from app.web.templating import _dinheiro

    assert _dinheiro({"value": 117.8, "currency": "BRL"}) == "R$ 117,80"
    assert _dinheiro(1234.5) == "R$ 1.234,50"
    assert _dinheiro(None) == "—"


async def test_detalhe_mostra_total_e_precos_formatados(admin, pedido, erp_app):
    from sqlalchemy import update

    from app.models.pedido import PedidoRow

    dados_novos = {
        "total": {"orderAmount": {"value": 117.8, "currency": "BRL"}},
        "items": [
            {"name": "Pizza", "quantity": 2, "unitPrice": {"value": 58.9, "currency": "BRL"}}
        ],
    }
    async with erp_app.state.db.sessionmaker() as session:
        row = await session.get(PedidoRow, pedido)
        await session.execute(
            update(PedidoRow)
            .where(PedidoRow.id == pedido)
            .values(dados={**row.dados, **dados_novos})
        )
        await session.commit()
    texto = (await admin.get(f"/admin/pedidos/{pedido}")).text
    assert "R$ 117,80" in texto and "R$ 58,90" in texto
    assert "{'value'" not in texto
