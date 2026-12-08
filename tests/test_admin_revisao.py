"""Correções da revisão da parte B (itens 2 a 6): coleção desconhecida, entrada faltando ou
inválida, preço negativo, URL com esquema perigoso e ids que vão em URL.
"""

from tests.helpers_admin import doc_do_banco
from tests.test_admin_restaurantes import CADASTRO


async def _com_restaurante(erp_client, seed: dict) -> str:
    await erp_client.post("/erp/merchants/import", json=seed)
    return seed["id"]


async def test_colecao_desconhecida_nao_grava_nada(admin, erp_client, erp_app, seed):
    mid = await _com_restaurante(erp_client, seed)
    antes = await doc_do_banco(erp_app, mid)
    servico = antes["services"][0]["id"]

    # Antes: o serviço era apagado e só depois a tela respondia 404.
    assert (
        await admin.post(f"/admin/restaurantes/{mid}/cardapio/services/{servico}/apagar")
    ).status_code == 404
    assert (await admin.post(f"/admin/restaurantes/{mid}/cardapio/basicInfo")).status_code == 404
    assert (
        await admin.post(f"/admin/restaurantes/{mid}/cardapio/basicInfo/x/editar")
    ).status_code == 404
    assert (
        await admin.post(f"/admin/restaurantes/{mid}/cardapio/nao-existe", data={"nome": "x"})
    ).status_code == 404
    assert (
        await admin.get(f"/admin/restaurantes/{mid}/cardapio/services/x/editar")
    ).status_code == 404

    depois = await doc_do_banco(erp_app, mid)
    assert depois["services"] == antes["services"]
    assert depois["basicInfo"] == antes["basicInfo"]


async def test_restaurante_inexistente_responde_404_em_vez_de_500(admin):
    assert (await admin.post("/admin/restaurantes/nao-existe/chave")).status_code == 404
    assert (
        await admin.post(
            "/admin/restaurantes/nao-existe/dados",
            data={"nome": "x", "telefone": "1", "status": "AVAILABLE"},
        )
    ).status_code == 404
    assert (
        await admin.post(
            "/admin/restaurantes/nao-existe/cardapio/items", data={"nome": "x", "unidade": "UN"}
        )
    ).status_code == 404


async def test_campos_faltando_respondem_422_e_nao_gravam(admin, erp_client, erp_app, seed):
    mid = await _com_restaurante(erp_client, seed)
    antes = await doc_do_banco(erp_app, mid)

    dados = await admin.post(
        f"/admin/restaurantes/{mid}/dados", data={"nome": "Novo", "status": "AVAILABLE"}
    )
    assert dados.status_code == 422 and "telefone" in dados.text

    servico = await admin.post(
        f"/admin/restaurantes/{mid}/servicos",
        data={"tipo": "DELIVERY", "inicio": "10:00", "fim": "22:00"},
    )
    assert servico.status_code == 422 and "menu_id" in servico.text

    servico_id = antes["services"][0]["id"]
    horario = await admin.post(
        f"/admin/restaurantes/{mid}/servicos/{servico_id}/horarios", data={"inicio": "10:00"}
    )
    assert horario.status_code == 422 and "fim" in horario.text

    depois = await doc_do_banco(erp_app, mid)
    assert depois["basicInfo"] == antes["basicInfo"] and depois["services"] == antes["services"]


async def test_latitude_nao_numerica_responde_422(admin):
    resposta = await admin.post("/admin/restaurantes/novo", data={**CADASTRO, "latitude": "abc"})
    assert resposta.status_code == 422 and "latitude" in resposta.text


async def test_opcao_com_grupo_inexistente_responde_404(admin, erp_client, erp_app, seed):
    mid = await _com_restaurante(erp_client, seed)
    resposta = await admin.post(
        f"/admin/restaurantes/{mid}/cardapio/optionGroups/nao-existe/opcoes/x/apagar"
    )
    assert resposta.status_code == 404


async def test_preco_negativo_nao_grava(admin, erp_client, erp_app, seed):
    mid = await _com_restaurante(erp_client, seed)
    base = f"/admin/restaurantes/{mid}/cardapio"
    doc = await doc_do_banco(erp_app, mid)
    await admin.post(
        f"{base}/optionGroups",
        data={"nome": "Extras", "minimo": "0", "maximo": "2", "metodo_preco": "SUM"},
    )
    grupo = next(
        g for g in (await doc_do_banco(erp_app, mid))["optionGroups"] if g["name"] == "Extras"
    )
    item_id = doc["items"][0]["id"]

    resposta = await admin.post(
        f"{base}/optionGroups/{grupo['id']}/opcoes", data={"item_id": item_id, "preco": "-5"}
    )
    assert resposta.status_code == 422
    depois = await doc_do_banco(erp_app, mid)
    grupo_depois = next(g for g in depois["optionGroups"] if g["id"] == grupo["id"])
    assert grupo_depois.get("options", []) == []


async def test_imagem_com_javascript_nao_grava(admin, erp_client, erp_app, seed):
    mid = await _com_restaurante(erp_client, seed)
    base = f"/admin/restaurantes/{mid}/cardapio"
    resposta = await admin.post(
        f"{base}/items",
        data={
            "nome": "Item perigoso",
            "descricao": "",
            "unidade": "UN",
            "imagem": "javascript:alert(1)",
        },
    )
    assert resposta.status_code == 422
    assert not any(
        i["name"] == "Item perigoso" for i in (await doc_do_banco(erp_app, mid))["items"]
    )


async def test_logo_com_javascript_nao_cadastra(admin):
    resposta = await admin.post(
        "/admin/restaurantes/novo", data={**CADASTRO, "logo": "javascript:alert(1)"}
    )
    assert resposta.status_code == 422
    assert "Pizzaria Teste" not in (await admin.get("/admin/restaurantes")).text


async def test_id_com_caractere_de_url_vai_codificado(admin, erp_client, seed):
    """Um id com "#" (vindo de JSON) não pode quebrar os caminhos das ações da tela."""
    mid = seed["id"].replace("-", "#", 1)  # mesmo tamanho, mas o "#" quebraria a URL sem encode
    await erp_client.post("/erp/merchants/import", json={**seed, "id": mid})
    codificado = mid.replace("#", "%23")
    pagina = await admin.get(f"/admin/restaurantes/{codificado}")
    assert pagina.status_code == 200
    assert f"/admin/restaurantes/{codificado}/apagar" in pagina.text
    assert f"/admin/restaurantes/{mid}/" not in pagina.text
    assert (await admin.get(f"/admin/restaurantes/{codificado}/aba/dados")).status_code == 200


async def test_apagar_inexistente_responde_404_e_nao_grava(admin, erp_client, erp_app, seed):
    """Apagar o que não existe: 404 como o editar, e o cardápio não muda."""
    mid = await _com_restaurante(erp_client, seed)
    antes = await doc_do_banco(erp_app, mid)
    base = f"/admin/restaurantes/{mid}/cardapio"
    assert (await admin.post(f"{base}/categories/nao-existe/apagar")).status_code == 404
    assert (await admin.post(f"{base}/items/nao-existe/apagar")).status_code == 404
    assert (await admin.post(f"{base}/optionGroups/nao-existe/opcoes/x/apagar")).status_code == 404
    assert await doc_do_banco(erp_app, mid) == antes
