"""Tipos comuns do Open Delivery v1.7.1 (docs/spec/opendelivery-1.7.1.yaml).

Convenções:
- Os nomes dos campos Python são os mesmos do JSON da spec (camelCase), para facilitar a
  conferência com a documentação. Só há alias quando o nome não é um identificador válido
  (ex.: `CRC-32`).
- Valores monetários são `Decimal` internamente e saem como número no JSON.
- `extra="allow"`: campos que não conhecemos (versões futuras da spec) são preservados.
- Enums de dados que *recebemos* da OA (pedido, evento) usam `Lenient[...]`: aceitam valores
  fora da lista, porque a própria spec tem inconsistências no enum de eventos. Dados que nós
  *produzimos* (merchant) usam o enum estrito.
"""

from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

Money = Annotated[
    Decimal,
    PlainSerializer(lambda v: float(v), return_type=float, when_used="json"),
]


def _format_datetime(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


DateTime = Annotated[
    datetime,
    PlainSerializer(_format_datetime, return_type=str, when_used="json"),
]
"""Data/hora; sai em UTC com milissegundos (ex.: 2026-12-03T12:00:00.000Z), como na spec."""

type Lenient[E: StrEnum] = E | str
"""Enum que aceita valores desconhecidos (ficam como `str`)."""

CurrencyCode = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
CountryCode = Annotated[str, Field(pattern=r"^[A-Z]{2}$")]
Latitude = Annotated[float, Field(ge=-90, le=90)]
Longitude = Annotated[float, Field(ge=-180, le=180)]
MerchantId = Annotated[str, Field(min_length=36, max_length=100)]


class ODModel(BaseModel):
    model_config = ConfigDict(
        extra="allow",
        populate_by_name=True,
        serialize_by_alias=True,
        use_enum_values=True,
    )

    def to_od(self) -> dict:
        """Serializa no formato JSON da spec (aliases, sem campos nulos)."""
        return self.model_dump(mode="json", by_alias=True, exclude_none=True)


class Status(StrEnum):
    AVAILABLE = "AVAILABLE"
    UNAVAILABLE = "UNAVAILABLE"


class Unit(StrEnum):
    UN = "UN"
    KG = "KG"
    L = "L"
    OZ = "OZ"
    LB = "LB"
    GAL = "GAL"


class ServiceType(StrEnum):
    DELIVERY = "DELIVERY"
    TAKEOUT = "TAKEOUT"
    INDOOR = "INDOOR"


class OrderTiming(StrEnum):
    INSTANT = "INSTANT"
    SCHEDULED = "SCHEDULED"
    ONDEMAND = "ONDEMAND"


class Priority(StrEnum):
    PRIORITY1 = "PRIORITY1"
    PRIORITY2 = "PRIORITY2"
    PRIORITY3 = "PRIORITY3"
    PRIORITY4 = "PRIORITY4"
    PRIORITY5 = "PRIORITY5"


class CardBrand(StrEnum):
    VISA = "VISA"
    MASTERCARD = "MASTERCARD"
    DINERS = "DINERS"
    AMEX = "AMEX"
    HIPERCARD = "HIPERCARD"
    ELO = "ELO"
    AURA = "AURA"
    DISCOVER = "DISCOVER"
    VR_BENEFICIOS = "VR_BENEFICIOS"
    SODEXO = "SODEXO"
    TICKET = "TICKET"
    GOOD_CARD = "GOOD_CARD"
    BANESCARD = "BANESCARD"
    SOROCARD = "SOROCARD"
    POLICARD = "POLICARD"
    VALECARD = "VALECARD"
    AGICARD = "AGICARD"
    JCB = "JCB"
    CREDSYSTEM = "CREDSYSTEM"
    CABAL = "CABAL"
    GREEN_CARD = "GREEN_CARD"
    VEROCHEQUE = "VEROCHEQUE"
    AVISTA = "AVISTA"
    OTHER = "OTHER"


class Price(ODModel):
    value: Money
    currency: CurrencyCode


class ItemPrice(ODModel):
    value: Money
    originalValue: Money
    currency: CurrencyCode


class Image(ODModel):
    URL: str
    crc32: str | None = Field(default=None, alias="CRC-32")


class ImageType(StrEnum):
    MAIN = "MAIN"
    THUMB = "THUMB"


class ImageWithType(Image):
    type: ImageType


class Address(ODModel):
    country: CountryCode
    state: str
    city: str
    district: str
    street: str
    number: str
    postalCode: str
    complement: str
    reference: str | None = None
    latitude: Latitude
    longitude: Longitude


class ContactPhones(ODModel):
    commercialNumber: str
    whatsappNumber: str | None = None


class Error(ODModel):
    title: str
    status: int
