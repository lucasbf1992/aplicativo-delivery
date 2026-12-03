"""Schemas Pydantic do Open Delivery v1.7.1 (referência: docs/spec/opendelivery-1.7.1.yaml)."""

from app.schemas.opendelivery.auth import TokenRequest, TokenResponse
from app.schemas.opendelivery.common import Error, ODModel, Price
from app.schemas.opendelivery.event import AckEvent, Event, EventType
from app.schemas.opendelivery.merchant import (
    Merchant,
    MerchantAPIInfo,
    MerchantAvailability,
    MerchantStatus,
    MerchantUpdate,
)
from app.schemas.opendelivery.order import (
    Order,
    OrderConfirmed,
    OrderDetailsPatch,
    OrderDispatched,
    OrderTracking,
    RequestCancelled,
    RequestDenied,
)

__all__ = [
    "AckEvent",
    "Error",
    "Event",
    "EventType",
    "Merchant",
    "MerchantAPIInfo",
    "MerchantAvailability",
    "MerchantStatus",
    "MerchantUpdate",
    "ODModel",
    "Order",
    "OrderConfirmed",
    "OrderDetailsPatch",
    "OrderDispatched",
    "OrderTracking",
    "Price",
    "RequestCancelled",
    "RequestDenied",
    "TokenRequest",
    "TokenResponse",
]
