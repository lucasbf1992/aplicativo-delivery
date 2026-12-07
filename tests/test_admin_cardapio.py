"""Cardápio no /admin (T8.18–T8.23, T8.29): menus, categorias, itens, ofertas por serviço, grupos
de opções e opções, e disponibilidades. Confere o banco depois de cada ação.
"""

from tests.helpers_admin import doc_do_banco

COLECOES = ("menus", "categories", "items", "itemOffers", "optionGroups", "availabilities")


def _por_nome(objetos: list[dict], nome: str) -> dict:
    return next(o for o in objetos if o.get("name") == nome)


async def test_todas_as_telas_do_cardapio_respondem_200(admin, erp_client, seed):
    await erp_client.post("/erp/merchants/import", json=seed)
    for colecao in COLECOES:
        resposta = await admin.get(f"/admin/restaurantes/{seed['id']}/cardapio/{colecao}")
        assert resposta.status_code == 200, colecao


async def test_criar_cardapio_completo_grava_no_banco(admin, erp_client, erp_app, seed):
    await erp_client.post("/erp/merchants/import", json=seed)
    mid = seed["id"]
    base = f"/admin/restaurantes/{mid}/cardapio"

    assert (await admin.post(f"{base}/menus", data={"nome": "Menu Novo"})).status_code == 200
    menu = _por_nome((await doc_do_banco(erp_app, mid))["menus"], "Menu Novo")

    await admin.post(f"{base}/categories", data={"nome": "Cafés especiais", "menu_id": menu["id"]})
    categoria = _por_nome((await doc_do_banco(erp_app, mid))["categories"], "Cafés especiais")
    assert (
        categoria["id"]
        in _por_nome((await doc_do_banco(erp_app, mid))["menus"], "Menu Novo")["categoryId"]
    )

    await admin.post(
        f"{base}/items",
        data={
            "nome": "Pudim",
            "descricao": "de leite",
            "unidade": "UN",
            "imagem": "https://img.example/pudim.jpg",
        },
    )
    item = _por_nome((await doc_do_banco(erp_app, mid))["items"], "Pudim")
    assert item["image"]["URL"] == "https://img.example/pudim.jpg"

    # Oferta: o preço vai com vírgula, e a categoria escolhida define o serviço.
    await admin.post(
        f"{base}/itemOffers",
        data={"item_id": item["id"], "categoria_id": categoria["id"], "preco": "12,50"},
    )
    doc = await doc_do_banco(erp_app, mid)
    oferta = next(o for o in doc["itemOffers"] if o["itemId"] == item["id"])
    assert oferta["price"]["value"] == 12.5
    assert oferta["id"] in _por_nome(doc["categories"], "Cafés especiais")["itemOfferId"]

    await admin.post(
        f"{base}/optionGroups",
        data={"nome": "Extras", "minimo": "0", "maximo": "2", "metodo_preco": "SUM"},
    )
    grupo = _por_nome((await doc_do_banco(erp_app, mid))["optionGroups"], "Extras")
    await admin.post(
        f"{base}/optionGroups/{grupo['id']}/opcoes", data={"item_id": item["id"], "preco": "3.00"}
    )
    grupo = _por_nome((await doc_do_banco(erp_app, mid))["optionGroups"], "Extras")
    assert [o["itemId"] for o in grupo["options"]] == [item["id"]]

    await admin.post(
        f"{base}/availabilities", data={"dias": ["SATURDAY"], "inicio": "18:00", "fim": "23:00"}
    )
    disponibilidade = (await doc_do_banco(erp_app, mid))["availabilities"][-1]
    assert disponibilidade["hours"][0]["dayOfWeek"] == ["SATURDAY"]


async def test_editar_item_grava(admin, erp_client, erp_app, seed):
    await erp_client.post("/erp/merchants/import", json=seed)
    mid = seed["id"]
    item = seed["items"][0]
    resposta = await admin.post(
        f"/admin/restaurantes/{mid}/cardapio/items/{item['id']}/editar",
        data={"nome": "Borda renomeada", "descricao": "nova", "unidade": "UN", "imagem": ""},
    )
    assert "Alterado" in resposta.text
    alterado = next(i for i in (await doc_do_banco(erp_app, mid))["items"] if i["id"] == item["id"])
    assert alterado["name"] == "Borda renomeada"


async def test_apagar_categoria_tira_a_referencia_do_cardapio(admin, erp_client, erp_app, seed):
    await erp_client.post("/erp/merchants/import", json=seed)
    mid = seed["id"]
    categoria_id = seed["categories"][0]["id"]
    antes = (await doc_do_banco(erp_app, mid))["menus"]
    assert any(categoria_id in m.get("categoryId", []) for m in antes)

    resposta = await admin.post(
        f"/admin/restaurantes/{mid}/cardapio/categories/{categoria_id}/apagar"
    )
    assert "Apagado" in resposta.text
    depois = await doc_do_banco(erp_app, mid)
    assert all(c["id"] != categoria_id for c in depois["categories"])
    assert all(categoria_id not in m.get("categoryId", []) for m in depois["menus"])


async def test_cardapio_invalido_nao_grava_e_mostra_o_erro(admin, erp_client, erp_app, seed):
    await erp_client.post("/erp/merchants/import", json=seed)
    mid = seed["id"]
    antes = len((await doc_do_banco(erp_app, mid))["items"])
    resposta = await admin.post(
        f"/admin/restaurantes/{mid}/cardapio/items",
        data={"nome": "", "descricao": "", "unidade": "UN"},  # nome vazio: rejeitado
    )
    assert resposta.status_code == 422
    assert len((await doc_do_banco(erp_app, mid))["items"]) == antes
    assert "Nome" in resposta.text  # a tela diz qual campo faltou
