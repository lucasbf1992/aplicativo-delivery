"""Checagens estruturais do seed. A validação completa contra os schemas Pydantic da spec
entra na tarefa T1.6, quando os schemas existirem."""

import json
from pathlib import Path

import pytest

SEED = Path(__file__).resolve().parent.parent / "seed" / "restaurante_exemplo.json"

MERCHANT_REQUIRED = {
    "lastUpdate",
    "TTL",
    "id",
    "status",
    "basicInfo",
    "services",
    "items",
    "menus",
    "categories",
    "itemOffers",
}


@pytest.fixture(scope="module")
def merchant() -> dict:
    return json.loads(SEED.read_text(encoding="utf-8"))


def test_campos_obrigatorios(merchant):
    assert MERCHANT_REQUIRED <= merchant.keys()
    assert 500 <= merchant["TTL"] <= 86400
    assert merchant["id"].startswith(merchant["basicInfo"]["document"])
    assert len(merchant["basicInfo"]["document"]) == 14


def test_referencias_resolvem(merchant):
    item_ids = {i["id"] for i in merchant["items"]}
    offer_ids = {o["id"] for o in merchant["itemOffers"]}
    category_ids = {c["id"] for c in merchant["categories"]}
    menu_ids = {m["id"] for m in merchant["menus"]}
    group_ids = {g["id"] for g in merchant["optionGroups"]}
    availability_ids = {a["id"] for a in merchant["availabilities"]}

    for service in merchant["services"]:
        assert service["menuId"] in menu_ids
    for menu in merchant["menus"]:
        assert set(menu["categoryId"]) <= category_ids
    for category in merchant["categories"]:
        assert set(category["itemOfferId"]) <= offer_ids
        assert set(category["availabilityId"]) <= availability_ids
    for offer in merchant["itemOffers"]:
        assert offer["itemId"] in item_ids
        assert set(offer.get("optionGroupsId", [])) <= group_ids
    for group in merchant["optionGroups"]:
        assert group["minPermitted"] <= group["maxPermitted"]
        for option in group["options"]:
            assert option["itemId"] in item_ids


def test_ids_unicos(merchant):
    ids = [
        x["id"]
        for key in ("items", "itemOffers", "categories", "menus", "optionGroups", "services")
        for x in merchant[key]
    ]
    assert len(ids) == len(set(ids))


def test_delivery_tem_area(merchant):
    for service in merchant["services"]:
        if service["serviceType"] == "DELIVERY":
            assert "serviceArea" in service
