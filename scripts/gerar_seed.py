"""Gera seed/restaurante_exemplo.json: um restaurante fictício no formato Open Delivery v1.7.1.

O arquivo segue o schema `Merchant` (resposta de GET /v1/merchant), então serve tanto para
popular o banco do ERP (importação) quanto como referência do que o ERP deve expor.

Os UUIDs são derivados de nomes (uuid5), então rodar o script de novo gera os mesmos IDs e a
importação pode ser repetida sem duplicar registros.

Uso: uv run python scripts/gerar_seed.py
"""

import json
import uuid
from pathlib import Path

NAMESPACE = uuid.UUID("6f1c2a3e-0d4b-4c5e-9a7f-1b2c3d4e5f60")
DOCUMENT = "11222333000181"  # CNPJ fictício usado em exemplos
BRL = "BRL"
OUT = Path(__file__).resolve().parent.parent / "seed" / "restaurante_exemplo.json"
IMG = "https://picsum.photos/seed"


def uid(*parts: str) -> str:
    return str(uuid.uuid5(NAMESPACE, ":".join(parts)))


def price(value: float) -> dict:
    return {"value": value, "currency": BRL}


def item_price(value: float, original: float | None = None) -> dict:
    return {"value": value, "originalValue": original or value, "currency": BRL}


def hours(days: list[str], start: str, end: str) -> dict:
    return {"dayOfWeek": days, "timePeriods": {"startTime": start, "endTime": end}}


WEEKDAYS = ["TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY"]
WEEKEND = ["SATURDAY", "SUNDAY"]
WEEK_HOURS = [hours(WEEKDAYS, "18:00:00", "23:00:00"), hours(WEEKEND, "11:30:00", "23:30:00")]

# Cardápio: categoria -> lista de (código, nome, descrição, preço, preço original, grupos)
CATALOG = {
    "Pizzas": [
        (
            "PZ01",
            "Pizza Margherita",
            "Molho de tomate, mussarela, manjericão e azeite.",
            54.9,
            None,
            ["borda"],
        ),
        (
            "PZ02",
            "Pizza Calabresa",
            "Molho de tomate, mussarela, calabresa e cebola roxa.",
            56.9,
            None,
            ["borda"],
        ),
        (
            "PZ03",
            "Pizza Quatro Queijos",
            "Mussarela, gorgonzola, parmesão e provolone.",
            62.9,
            69.9,
            ["borda"],
        ),
        (
            "PZ04",
            "Pizza Portuguesa",
            "Presunto, ovos, cebola, ervilha, azeitona e mussarela.",
            59.9,
            None,
            ["borda"],
        ),
    ],
    "Massas": [
        (
            "MS01",
            "Espaguete à Bolonhesa",
            "Espaguete com molho de carne cozido lentamente.",
            42.9,
            None,
            ["adicionais"],
        ),
        (
            "MS02",
            "Lasanha de Berinjela",
            "Camadas de berinjela, molho de tomate e queijos.",
            46.9,
            None,
            ["adicionais"],
        ),
        (
            "MS03",
            "Nhoque ao Sugo",
            "Nhoque de batata com molho de tomate fresco.",
            39.9,
            None,
            ["adicionais"],
        ),
    ],
    "Bebidas": [
        ("BB01", "Refrigerante Lata 350ml", "Escolha o sabor.", 7.0, None, ["sabor_refri"]),
        ("BB02", "Suco Natural 500ml", "Laranja, limão ou maracujá.", 12.0, None, ["sabor_suco"]),
        ("BB03", "Água Mineral 500ml", "Com ou sem gás.", 5.0, None, []),
    ],
    "Sobremesas": [
        ("SB01", "Tiramisù", "Clássico italiano com café e mascarpone.", 22.0, None, []),
        ("SB02", "Pizza Doce de Chocolate", "Chocolate ao leite e morangos.", 44.9, None, []),
    ],
}

# Grupos de opções: chave -> (nome, min, max, [(código, nome, preço)])
OPTION_GROUPS = {
    "borda": (
        "Borda recheada",
        0,
        1,
        [
            ("OP-BORDA-CAT", "Borda de catupiry", 9.0),
            ("OP-BORDA-CHE", "Borda de cheddar", 9.0),
            ("OP-BORDA-CHO", "Borda de chocolate", 11.0),
        ],
    ),
    "adicionais": (
        "Adicionais",
        0,
        3,
        [
            ("OP-ADD-PARM", "Parmesão extra", 4.0),
            ("OP-ADD-BACON", "Bacon", 6.0),
            ("OP-ADD-PAO", "Pão de alho", 8.0),
        ],
    ),
    "sabor_refri": (
        "Sabor do refrigerante",
        1,
        1,
        [
            ("OP-REF-COLA", "Cola", 0.0),
            ("OP-REF-GUAR", "Guaraná", 0.0),
            ("OP-REF-LIM", "Limão", 0.0),
        ],
    ),
    "sabor_suco": (
        "Sabor do suco",
        1,
        1,
        [
            ("OP-SUC-LAR", "Laranja", 0.0),
            ("OP-SUC-LIM", "Limão", 0.0),
            ("OP-SUC-MAR", "Maracujá", 0.0),
        ],
    ),
}


def build() -> dict:
    merchant_id = f"{DOCUMENT}-{uid('merchant')}"
    menu_id = uid("menu", "principal")
    availability_id = uid("availability", "padrao")

    items: list[dict] = []
    item_offers: list[dict] = []
    categories: list[dict] = []
    option_groups: list[dict] = []

    # Cada opção também é um Item (Option.itemId aponta para ele).
    for g_index, (key, (name, min_p, max_p, options)) in enumerate(OPTION_GROUPS.items()):
        group_options = []
        for o_index, (code, o_name, o_price) in enumerate(options):
            item_id = uid("item", code)
            items.append(
                {
                    "id": item_id,
                    "name": o_name,
                    "description": o_name,
                    "externalCode": code,
                    "status": "AVAILABLE",
                    "unit": "UN",
                }
            )
            group_options.append(
                {
                    "id": uid("option", code),
                    "itemId": item_id,
                    "index": o_index,
                    "status": "AVAILABLE",
                    "price": item_price(o_price),
                    "maxPermitted": 1,
                }
            )
        option_groups.append(
            {
                "id": uid("optionGroup", key),
                "index": g_index,
                "name": name,
                "externalCode": f"GRP-{key.upper()}",
                "status": "AVAILABLE",
                "minPermitted": min_p,
                "maxPermitted": max_p,
                "priceMethod": "SUM",
                "options": group_options,
            }
        )

    offer_index = 0
    for c_index, (cat_name, entries) in enumerate(CATALOG.items()):
        offer_ids = []
        for code, name, description, value, original, groups in entries:
            item_id = uid("item", code)
            offer_id = uid("itemOffer", code)
            items.append(
                {
                    "id": item_id,
                    "name": name,
                    "description": description,
                    "externalCode": code,
                    "status": "AVAILABLE",
                    "images": [{"URL": f"{IMG}/{code}/640/480", "type": "MAIN"}],
                    "serving": 1,
                    "unit": "UN",
                }
            )
            offer = {
                "id": offer_id,
                "itemId": item_id,
                "index": offer_index,
                "status": "AVAILABLE",
                "price": item_price(value, original),
                "availabilityId": [availability_id],
            }
            if groups:
                offer["optionGroupsId"] = [uid("optionGroup", g) for g in groups]
            item_offers.append(offer)
            offer_ids.append(offer_id)
            offer_index += 1
        categories.append(
            {
                "id": uid("category", cat_name),
                "index": c_index,
                "name": cat_name,
                "externalCode": f"CAT-{c_index + 1:02d}",
                "status": "AVAILABLE",
                "availabilityId": [availability_id],
                "itemOfferId": offer_ids,
            }
        )

    # Informações nutricionais de exemplo
    nutrition = {
        "PZ01": ("Fatia de 120 g", "290 Cal", ["GLUTEN", "MILK"], ["VEGETARIAN"]),
        "MS02": ("Porção de 400 g", "520 Cal", ["MILK", "EGGS"], ["VEGETARIAN"]),
        "BB03": ("Garrafa de 500 ml", "0 Cal", ["NO_DECLARED_ALLERGENS"], ["VEGAN", "GLUTEN_FREE"]),
    }
    for item in items:
        if info := nutrition.get(item["externalCode"]):
            desc, cal, allergens, diets = info
            item["nutritionalInfo"] = {
                "description": desc,
                "calories": cal,
                "allergen": allergens,
                "suitableDiet": diets,
                "isAlcoholic": False,
            }

    service_hours = {
        "weekHours": WEEK_HOURS,
        "holidayHours": [
            {
                "date": "2026-12-25",
                "timePeriods": {"startTime": "11:30:00", "endTime": "16:00:00"},
            }
        ],
    }
    lat, lng = -23.561414, -46.655881

    return {
        "lastUpdate": "2026-12-03T12:00:00.000Z",
        "TTL": 3600,
        "id": merchant_id,
        "status": "AVAILABLE",
        "basicInfo": {
            "name": "Cantina Bella Massa",
            "document": DOCUMENT,
            "corporateName": "Bella Massa Alimentos Ltda (fictícia)",
            "description": "Pizzas de fermentação natural e massas artesanais.",
            "averageTicket": 75.0,
            "averagePreparationTime": 30,
            "minOrderValue": price(30.0),
            "merchantType": "RESTAURANT",
            "merchantCategories": ["PIZZA", "ITALIAN", "PASTA"],
            "address": {
                "country": "BR",
                "state": "SP",
                "city": "São Paulo",
                "district": "Bela Vista",
                "street": "Rua Exemplo",
                "number": "100",
                "postalCode": "01310100",
                "complement": "Loja 1",
                "reference": "Endereço fictício para testes",
                "latitude": lat,
                "longitude": lng,
            },
            "contactEmails": ["contato@bellamassa.example"],
            "contactPhones": {
                "commercialNumber": "+551130000000",
                "whatsappNumber": "+5511900000000",
            },
            "logoImage": {"URL": f"{IMG}/bellamassa-logo/256/256"},
            "bannerImage": {"URL": f"{IMG}/bellamassa-banner/1200/400"},
            "createdAt": "2026-01-10T09:00:00.000Z",
            "acceptedCards": ["VISA", "MASTERCARD", "ELO", "AMEX", "VR_BENEFICIOS", "TICKET"],
        },
        "services": [
            {
                "id": uid("service", "DELIVERY"),
                "status": "AVAILABLE",
                "serviceType": "DELIVERY",
                "serviceTiming": {
                    "timing": ["INSTANT", "SCHEDULED"],
                    "schedule": {
                        "scheduleTimeWindow": "30_MINUTES",
                        "scheduleStartWindow": "60_MINUTES",
                        "scheduleEndWindow": "120_MINUTES",
                    },
                },
                "menuId": menu_id,
                "serviceArea": {
                    "id": uid("serviceArea", "DELIVERY"),
                    "geoRadius": {
                        "geoMidpointLatitude": lat,
                        "geoMidpointLongitude": lng,
                        "radius": [
                            {"size": 3000, "price": price(5.0), "estimateDeliveryTime": 35},
                            {"size": 6000, "price": price(9.0), "estimateDeliveryTime": 50},
                        ],
                    },
                },
                "serviceHours": {"id": uid("serviceHours", "DELIVERY"), **service_hours},
            },
            {
                "id": uid("service", "TAKEOUT"),
                "status": "AVAILABLE",
                "serviceType": "TAKEOUT",
                "serviceTiming": {"timing": ["INSTANT"]},
                "menuId": menu_id,
                "serviceHours": {"id": uid("serviceHours", "TAKEOUT"), **service_hours},
            },
        ],
        "menus": [
            {
                "id": menu_id,
                "name": "Cardápio principal",
                "description": "Cardápio completo da casa",
                "externalCode": "MENU-01",
                "categoryId": [c["id"] for c in categories],
            }
        ],
        "categories": categories,
        "itemOffers": item_offers,
        "items": items,
        "optionGroups": option_groups,
        "availabilities": [
            {
                "id": availability_id,
                "startDate": "2026-01-01",
                "endDate": "2027-12-31",
                "hours": WEEK_HOURS,
            }
        ],
    }


if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(build(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Seed gerado em {OUT}")
