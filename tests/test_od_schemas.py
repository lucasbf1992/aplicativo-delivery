"""Validação dos schemas Pydantic contra a spec Open Delivery v1.7.1 salva em docs/spec/.

Três tipos de checagem:
1. Os exemplos completos da spec (merchant, token) e o seed validam.
2. Para cada schema, uma instância montada a partir dos `example` de cada campo da spec
   (com valores padrão por tipo quando não há exemplo) valida no modelo Pydantic.
3. Todo campo declarado na spec existe no modelo Pydantic correspondente, e os campos
   obrigatórios da spec são obrigatórios no modelo.
"""

import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import BaseModel

from app.core.security import sign_body, verify_signature
from app.schemas.opendelivery import auth, event, merchant, order
from app.schemas.opendelivery.common import ODModel

ROOT = Path(__file__).resolve().parent.parent
SPEC = yaml.safe_load((ROOT / "docs/spec/opendelivery-1.7.1.yaml").read_text(encoding="utf-8"))
SCHEMAS = SPEC["components"]["schemas"]

# schema da spec -> modelo Pydantic
MODELS: dict[str, type[ODModel]] = {
    "Merchant": merchant.Merchant,
    "BasicInfo": merchant.BasicInfo,
    "Service": merchant.Service,
    "ServiceArea": merchant.ServiceArea,
    "Polygon": merchant.Polygon,
    "GeoRadius": merchant.GeoRadius,
    "ServiceHours": merchant.ServiceHours,
    "Hours": merchant.Hours,
    "TimePeriods": merchant.TimePeriods,
    "HolidayHours": merchant.HolidayHours,
    "Menu": merchant.Menu,
    "Category": merchant.Category,
    "ItemOffer": merchant.ItemOffer,
    "Item": merchant.Item,
    "NutritionalInfo": merchant.NutritionalInfo,
    "OptionGroup": merchant.OptionGroup,
    "Option": merchant.Option,
    "Availability": merchant.Availability,
    "MerchantStatus": merchant.MerchantStatus,
    "MerchantAPIInfo": merchant.MerchantAPIInfo,
    "Order": order.Order,
    "OrderConfirmed": order.OrderConfirmed,
    "RequestCancelled": order.RequestCancelled,
    "RequestDenied": order.RequestDenied,
    "OrderDispatched": order.OrderDispatched,
    "OrderTracking": order.OrderTracking,
    "DeliveryTrackingInfo": order.DeliveryTrackingInfo,
    "DeliveryTrackingInfoDisptach": order.DeliveryTrackingInfoDispatch,
    "DeliveryConfirmationCode": order.DeliveryConfirmationCode,
    "Event": event.Event,
    "AckEvents": event.AckEvent,
    "TokenResponse": auth.TokenResponse,
}

# Valores padrão quando o campo da spec não tem `example`.
FORMAT_DEFAULTS = {
    "uuid": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
    "date-time": "2026-12-03T12:00:00.000Z",
    "date": "2026-12-03",
    "time": "10:00:00",
    "uri": "https://example.com/x",
    "URI": "https://example.com/x",
}


def resolve(schema: dict) -> dict:
    """Resolve $ref e achata allOf em um único schema de objeto."""
    if "$ref" in schema:
        ref = schema["$ref"].removeprefix("#/").split("/")
        node: Any = SPEC
        for part in ref:
            node = node[part]
        return resolve(node)
    if "allOf" in schema:
        merged: dict = {"type": "object", "properties": {}, "required": []}
        for part in schema["allOf"]:
            sub = resolve(part)
            merged["properties"].update(sub.get("properties", {}))
            merged["required"] += sub.get("required", [])
        for key in ("properties", "required"):
            if key in schema:
                merged[key] = (
                    {**merged[key], **schema[key]}
                    if key == "properties"
                    else merged[key] + schema[key]
                )
        return merged
    return schema


def sample(schema: dict, name: str = "") -> Any:
    """Monta um valor de exemplo para o schema, preferindo os `example` da spec."""
    schema = resolve(schema)
    kind = schema.get("type")
    if kind == "object" or "properties" in schema:
        return {k: sample(v, k) for k, v in schema.get("properties", {}).items()}
    if kind == "array":
        if "example" in schema and isinstance(schema["example"], list):
            return schema["example"][:1]
        return [sample(schema.get("items", {}), name)]
    if "example" in schema and not isinstance(schema["example"], (dict, list)):
        value = schema["example"]
        if kind == "string" and not isinstance(value, str):
            value = str(value)
        if "enum" in schema and value not in schema["enum"]:
            return schema["enum"][0]
        return value
    if "enum" in schema:
        return schema["enum"][0]
    if kind in ("number", "integer"):
        return 1
    if kind == "boolean":
        return True
    if fmt := schema.get("format"):
        if fmt in FORMAT_DEFAULTS:
            return FORMAT_DEFAULTS[fmt]
    if "pattern" in schema:
        return {"^\\d{14}$": "11222333000181", "^[A-Z]{3}$": "BRL", "^[A-Z]{2}$": "BR"}.get(
            schema["pattern"], "1 Cal"
        )
    if schema.get("minLength", 0) > 10:
        return "11222333000181-3fa85f64-5717-4562-b3fc-2c963f66afa6"
    return name or "texto"


# ---------------------------------------------------------------- 1. exemplos completos


def test_exemplo_merchant_da_spec():
    example = SPEC["components"]["examples"]["merchantExample"]["value"]
    model = merchant.Merchant.model_validate(example)
    assert model.basicInfo.name


def test_exemplo_token_da_spec():
    example = SPEC["components"]["examples"]["tokenExample"]["value"]
    auth.TokenRequest.model_validate(example)


def test_seed_valida_e_ida_e_volta_preserva_conteudo():
    raw = json.loads((ROOT / "seed/restaurante_exemplo.json").read_text(encoding="utf-8"))
    assert merchant.Merchant.model_validate(raw).to_od() == raw


# ---------------------------------------------------------------- 2. instâncias por schema


@pytest.mark.parametrize("schema_name", sorted(MODELS))
def test_instancia_montada_da_spec_valida(schema_name):
    data = sample(SCHEMAS[schema_name])
    model = MODELS[schema_name].model_validate(data)
    # e o JSON gerado valida de novo (ida e volta)
    MODELS[schema_name].model_validate(model.to_od())


# ---------------------------------------------------------------- 3. cobertura de campos


def field_aliases(model: type[BaseModel]) -> dict[str, bool]:
    """alias JSON -> obrigatório?"""
    return {(info.alias or name): info.is_required() for name, info in model.model_fields.items()}


def nested_models(model: type[BaseModel]):
    """Mapeia alias -> modelo aninhado (objeto ou lista de objetos)."""
    import typing

    result = {}
    for name, info in model.model_fields.items():
        stack = [info.annotation]
        while stack:
            tp = stack.pop()
            if isinstance(tp, type) and issubclass(tp, BaseModel):
                result[info.alias or name] = tp
                break
            stack.extend(typing.get_args(tp))
    return result


def check_coverage(schema: dict, model: type[BaseModel], path: str, problems: list[str]):
    schema = resolve(schema)
    if schema.get("type") == "array":
        schema = resolve(schema.get("items", {}))
    props = schema.get("properties", {})
    required = set(schema.get("required", []))
    fields = field_aliases(model)
    children = nested_models(model)
    for prop, prop_schema in props.items():
        if prop not in fields:
            problems.append(f"{path}.{prop}: ausente no modelo {model.__name__}")
            continue
        if prop in required and not fields[prop] and prop not in DEFAULTED_REQUIRED:
            problems.append(f"{path}.{prop}: obrigatório na spec, opcional no modelo")
        if prop in children:
            check_coverage(prop_schema, children[prop], f"{path}.{prop}", problems)


# Campos obrigatórios na spec que deixamos com valor padrão no modelo, de propósito.
DEFAULTED_REQUIRED = {"grant_type", "token_type"}


@pytest.mark.parametrize("schema_name", sorted(MODELS))
def test_modelo_cobre_todos_os_campos_da_spec(schema_name):
    problems: list[str] = []
    check_coverage(SCHEMAS[schema_name], MODELS[schema_name], schema_name, problems)
    assert not problems, "\n".join(problems)


# ---------------------------------------------------------------- comportamento


def test_evento_desconhecido_e_aceito():
    data = sample(SCHEMAS["Event"]) | {"eventType": "CANCELLATION_DENIED"}
    assert event.Event.model_validate(data).eventType == "CANCELLATION_DENIED"


def test_ack_a_partir_do_evento_usa_campo_id():
    ev = event.Event.model_validate(sample(SCHEMAS["Event"]))
    ack = event.AckEvent.from_event(ev).to_od()
    assert ack == {"id": ev.eventId, "orderId": ev.orderId, "eventType": ev.eventType}


def test_merchant_rejeita_enum_desconhecido():
    data = sample(SCHEMAS["Service"]) | {"serviceType": "DRONE"}
    with pytest.raises(ValueError):
        merchant.Service.model_validate(data)


def test_valores_monetarios_saem_como_numero():
    price = order.Price.model_validate({"value": "10.50", "currency": "BRL"})
    assert price.to_od() == {"value": 10.5, "currency": "BRL"}


def test_assinatura_webhook():
    body = b'{"eventId":"1"}'
    signature = sign_body(body, "segredo")
    assert signature == signature.lower() and len(signature) == 64
    assert verify_signature(body, "segredo", signature)
    assert verify_signature(body, "segredo", signature.upper())
    assert not verify_signature(body, "outro", signature)
    assert not verify_signature(body + b" ", "segredo", signature)
    assert not verify_signature(body, "segredo", None)
