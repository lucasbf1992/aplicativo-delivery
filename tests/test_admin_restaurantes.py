"""Faixa de restaurantes no /admin (T8.12–T8.17, T8.29): lista e cadastro, abas, chave de API,
serviços e horários, importação de JSON e apagar com confirmação na tela.

As telas gravam pelos serviços (catalogo, importacao); aqui confere-se o banco depois de cada ação.
"""

import json
import re

import httpx

from app.core.security import hash_api_key
from tests.helpers_admin import doc_do_banco, existe_no_banco

CADASTRO = {
    "nome": "Pizzaria Teste",
    "documento": "12345678000199",
    "razao": "Pizzaria Teste Ltda",
    "descricao": "Pizza de teste",
    "email": "contato@pizzaria.example",
    "telefone": "+5511911111111",
    "categorias": "PIZZA",
    "cep": "01310100",
    "uf": "SP",
    "cidade": "São Paulo",
    "bairro": "Centro",
    "rua": "Rua Teste",
    "numero": "10",
    "status": "AVAILABLE",
}


async def test_lista_e_cadastro_gravam_o_restaurante(admin, erp_app):
    assert (await admin.get("/admin/restaurantes")).status_code == 200
    assert (await admin.get("/admin/restaurantes/novo")).status_code == 200

    resposta = await admin.post("/admin/restaurantes/novo", data=CADASTRO)
    assert resposta.status_code == 200, resposta.text
    assert "Chave de API" in resposta.text  # mostrada uma vez, na própria resposta
    assert "Pizzaria Teste" in (await admin.get("/admin/restaurantes")).text
    async with erp_app.state.db.sessionmaker() as session:
        from app.services import catalogo

        listados = await catalogo.listar(session)
    assert [m.basic_info["name"] for m in listados] == ["Pizzaria Teste"]


async def test_cadastro_com_erro_mostra_a_mensagem(admin):
    resposta = await admin.post("/admin/restaurantes/novo", data={**CADASTRO, "documento": "123"})
    assert resposta.status_code == 422
    assert "basicInfo" in resposta.text  # erro de validação do schema, na tela


async def test_detalhe_e_todas_as_abas_respondem_200(admin, erp_client, seed):
    await erp_client.post("/erp/merchants/import", json=seed)
    assert (await admin.get(f"/admin/restaurantes/{seed['id']}")).status_code == 200
    for aba in ("dados", "servicos", "cardapio", "integracoes"):
        resposta = await admin.get(f"/admin/restaurantes/{seed['id']}/aba/{aba}")
        assert resposta.status_code == 200, aba
    assert (
        "Cantina Bella Massa"
        in (await admin.get(f"/admin/restaurantes/{seed['id']}/aba/dados")).text
    )


async def test_salvar_dados_grava_no_banco(admin, erp_client, erp_app, seed):
    await erp_client.post("/erp/merchants/import", json=seed)
    mid = seed["id"]
    resposta = await admin.post(
        f"/admin/restaurantes/{mid}/dados",
        data={
            "nome": "Cantina Renomeada",
            "descricao": "Nova",
            "telefone": "+5511900000001",
            "email": "novo@example.test",
            "status": "AVAILABLE",
        },
    )
    assert resposta.status_code == 200 and "Dados salvos" in resposta.text
    assert (await doc_do_banco(erp_app, mid))["basicInfo"]["name"] == "Cantina Renomeada"


async def test_trocar_chave_mostra_uma_vez_e_guarda_so_o_hash(admin, erp_client, erp_app, seed):
    await erp_client.post("/erp/merchants/import", json=seed)
    mid = seed["id"]
    resposta = await admin.post(f"/admin/restaurantes/{mid}/chave")
    chave = re.search(r"Chave de API: ([\w-]+)", resposta.text).group(1)
    assert len(chave) > 30

    depois = await admin.get(f"/admin/restaurantes/{mid}/aba/dados")
    assert chave not in depois.text  # não volta a aparecer
    from app.models.merchant import MerchantRow

    async with erp_app.state.db.sessionmaker() as session:
        guardado = await session.get(MerchantRow, mid)
    assert guardado.api_key_hash == hash_api_key(chave)  # só o hash no banco


async def test_servico_e_horario_gravam_e_apagam(admin, erp_client, erp_app, seed):
    await erp_client.post("/erp/merchants/import", json=seed)
    mid = seed["id"]
    menu_id = seed["menus"][0]["id"]
    antes = len((await doc_do_banco(erp_app, mid))["services"])

    criado = await admin.post(
        f"/admin/restaurantes/{mid}/servicos",
        data={
            "tipo": "TAKEOUT",
            "menu_id": menu_id,
            "status": "AVAILABLE",
            "dias": ["MONDAY", "TUESDAY"],
            "inicio": "11:00",
            "fim": "15:00",
        },
    )
    assert criado.status_code == 200 and "Serviço criado" in criado.text
    servicos = (await doc_do_banco(erp_app, mid))["services"]
    assert len(servicos) == antes + 1
    novo = servicos[-1]
    assert novo["serviceType"] == "TAKEOUT"
    assert novo["serviceHours"]["weekHours"][0]["timePeriods"]["startTime"] == "11:00:00"

    trocado = await admin.post(
        f"/admin/restaurantes/{mid}/servicos/{novo['id']}/horarios",
        data={"dias": ["SATURDAY"], "inicio": "18:00", "fim": "23:00"},
    )
    assert "Horários trocados" in trocado.text
    horario = (await doc_do_banco(erp_app, mid))["services"][-1]["serviceHours"]["weekHours"][0]
    assert horario["dayOfWeek"] == ["SATURDAY"]

    apagado = await admin.post(f"/admin/restaurantes/{mid}/servicos/{novo['id']}/apagar")
    assert "Serviço apagado" in apagado.text
    assert len((await doc_do_banco(erp_app, mid))["services"]) == antes


async def test_importar_mostra_erros_e_aceita_o_json_certo(admin, erp_app, seed):
    ruim = await admin.post("/admin/restaurantes/importar", data={"json": "{}"})
    assert ruim.status_code == 422

    texto = json.dumps(seed)
    certo = await admin.post("/admin/restaurantes/importar", data={"json": texto})
    assert certo.status_code == 200 and seed["id"] in certo.text
    assert await existe_no_banco(erp_app, seed["id"])


async def test_apagar_pede_confirmacao_na_tela_e_so_depois_apaga(admin, erp_client, erp_app, seed):
    await erp_client.post("/erp/merchants/import", json=seed)
    mid = seed["id"]
    confirmacao = await admin.get(f"/admin/restaurantes/{mid}/apagar")
    assert confirmacao.status_code == 200 and "Sim, apagar" in confirmacao.text
    assert await existe_no_banco(erp_app, mid)  # só a visita à confirmação não apaga

    apagou = await admin.post(f"/admin/restaurantes/{mid}/apagar", follow_redirects=False)
    assert apagou.status_code == 303
    assert not await existe_no_banco(erp_app, mid)


async def test_restaurantes_sem_login_redirecionam(erp_app, seed):
    transporte = httpx.ASGITransport(app=erp_app)
    async with httpx.AsyncClient(transport=transporte, base_url="http://erp") as anonimo:
        for url in (
            "/admin/restaurantes",
            "/admin/restaurantes/novo",
            f"/admin/restaurantes/{seed['id']}",
            "/admin/restaurantes/importar",
        ):
            resposta = await anonimo.get(url, follow_redirects=False)
            assert resposta.status_code == 303, url


async def test_criar_delivery_pela_tela_grava_area_e_v1_continua_valido(
    admin, erp_client, erp_app, seed
):
    """DELIVERY exige serviceArea (spec 1.7.1): a tela monta um círculo no endereço."""
    await erp_client.post("/erp/merchants/import", json=seed)
    mid = seed["id"]
    menu_id = seed["menus"][0]["id"]
    criado = await admin.post(
        f"/admin/restaurantes/{mid}/servicos",
        data={
            "tipo": "DELIVERY",
            "menu_id": menu_id,
            "status": "AVAILABLE",
            "dias": ["MONDAY"],
            "inicio": "11:00",
            "fim": "23:00",
            "raio": "4000",
        },
    )
    assert criado.status_code == 200 and "Serviço criado" in criado.text, criado.text
    novo = (await doc_do_banco(erp_app, mid))["services"][-1]
    assert novo["serviceType"] == "DELIVERY"
    area = novo["serviceArea"]["geoRadius"]
    endereco = seed["basicInfo"]["address"]
    assert area["geoMidpointLatitude"] == endereco["latitude"]
    assert area["geoMidpointLongitude"] == endereco["longitude"]
    assert area["radius"] == [{"size": 4000}]

    # A API continua respondendo um Merchant válido pelo schema da spec.
    chave = re.search(
        r"Chave de API: ([\w-]+)",
        (await admin.post(f"/admin/restaurantes/{mid}/chave")).text,
    ).group(1)
    v1 = await erp_client.get("/v1/merchant", headers={"Authorization": f"Bearer {chave}"})
    assert v1.status_code == 200, v1.text
    servico_v1 = next(s for s in v1.json()["services"] if s["id"] == novo["id"])
    assert servico_v1["serviceArea"]["geoRadius"]["radius"] == [{"size": 4000}]


async def test_delivery_sem_raio_nao_grava(admin, erp_client, erp_app, seed):
    await erp_client.post("/erp/merchants/import", json=seed)
    mid = seed["id"]
    antes = len((await doc_do_banco(erp_app, mid))["services"])
    resposta = await admin.post(
        f"/admin/restaurantes/{mid}/servicos",
        data={
            "tipo": "DELIVERY",
            "menu_id": seed["menus"][0]["id"],
            "inicio": "11:00",
            "fim": "23:00",
            "raio": "",
        },
    )
    assert resposta.status_code == 422 and "raio" in resposta.text
    assert len((await doc_do_banco(erp_app, mid))["services"]) == antes


async def test_erro_de_importacao_mostra_caminho_e_motivo_em_portugues(admin, seed):
    """Campo obrigatório ausente: caminho e motivo em português, sem texto cru do pydantic."""
    doc = json.loads(json.dumps(seed))
    del doc["basicInfo"]["name"]
    resposta = await admin.post("/admin/restaurantes/importar", data={"json": json.dumps(doc)})
    assert resposta.status_code == 422
    assert "basicInfo.name: campo obrigatório ausente" in resposta.text
    assert "Field required" not in resposta.text and "Input should be" not in resposta.text
