"""Schemas de eventos de pedido (polling, ack e webhook /v1/newEvent)."""

from enum import StrEnum

from app.schemas.opendelivery.common import DateTime, Lenient, ODModel


class EventType(StrEnum):
    """Lista da spec v1.7.1. Inclui valores que o texto da spec contradiz
    (`PREPARATION_REQUESTED`), por isso os campos usam `Lenient[EventType]`."""

    CREATED = "CREATED"
    CONFIRMED = "CONFIRMED"
    PREPARATION_REQUESTED = "PREPARATION_REQUESTED"
    PREPARING = "PREPARING"
    DISPATCHED = "DISPATCHED"
    READY_FOR_PICKUP = "READY_FOR_PICKUP"
    PICKUP_AREA_ASSIGNED = "PICKUP_AREA_ASSIGNED"
    PICKED_UP = "PICKED_UP"
    DELIVERED = "DELIVERED"
    CONCLUDED = "CONCLUDED"
    CANCELLATION_REQUESTED = "CANCELLATION_REQUESTED"
    CANCELLATION_REQUEST_DENIED = "CANCELLATION_REQUEST_DENIED"
    CANCELLED = "CANCELLED"
    ORDER_CANCELLATION_REQUEST = "ORDER_CANCELLATION_REQUEST"
    CANCELLED_DENIED = "CANCELLED_DENIED"


class EventMetadata(ODModel):
    """União dos metadados possíveis (cancelamento, retirada, confirmação)."""

    reason: str | None = None
    code: str | None = None
    clientId: str | None = None
    pickupArea: str | None = None


class Event(ODModel):
    """Evento de pedido: item da resposta de GET /v1/events:polling e corpo de
    POST /v1/newEvent (webhook)."""

    eventId: str
    eventType: Lenient[EventType]
    orderId: str
    orderURL: str
    createdAt: DateTime
    sourceAppId: str | None = None
    virtualBrand: str | None = None
    metadata: EventMetadata | None = None


class AckEvent(ODModel):
    """Item do corpo de POST /v1/events/acknowledgment (até 100 por chamada).

    Atenção: aqui o campo é `id` (não `eventId`)."""

    id: str
    orderId: str
    eventType: Lenient[EventType]

    @classmethod
    def from_event(cls, event: Event) -> AckEvent:
        return cls(id=event.eventId, orderId=event.orderId, eventType=event.eventType)


ACK_BATCH_LIMIT = 100
POLLING_MERCHANTS_LIMIT = 100
POLLING_RESPONSE_LIMIT = 1000
