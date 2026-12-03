"""Schemas do módulo Order: pedido (GET /v1/orders/{orderId}) e corpos das ações de status.

Pedidos chegam da OA, então os enums são `Lenient` (aceitam valores novos).
"""

from enum import StrEnum
from typing import Annotated

from pydantic import Field

from app.schemas.opendelivery.common import (
    CardBrand,
    CountryCode,
    CurrencyCode,
    DateTime,
    Latitude,
    Lenient,
    Longitude,
    MerchantId,
    Money,
    ODModel,
    OrderTiming,
    Price,
    Priority,
    ServiceType,
    Unit,
)
from app.schemas.opendelivery.event import EventType


class OrderCategory(StrEnum):
    FOOD = "FOOD"
    GROCERY = "GROCERY"
    DRUGSTORE = "DRUGSTORE"
    PETSTORE = "PETSTORE"


class FeeType(StrEnum):
    DELIVERY_FEE = "DELIVERY_FEE"
    SERVICE_FEE = "SERVICE_FEE"
    TIP = "TIP"
    MIN_ORDER_FEE = "MIN_ORDER_FEE"


class FeeReceiver(StrEnum):
    MARKETPLACE = "MARKETPLACE"
    MERCHANT = "MERCHANT"
    LOGISTIC_SERVICES = "LOGISTIC_SERVICES"


class DiscountTarget(StrEnum):
    CART = "CART"
    DELIVERY_FEE = "DELIVERY_FEE"
    ITEM = "ITEM"


class Sponsor(StrEnum):
    MARKETPLACE = "MARKETPLACE"
    MERCHANT = "MERCHANT"
    CHAIN = "CHAIN"


class PaymentType(StrEnum):
    PREPAID = "PREPAID"
    PENDING = "PENDING"


class PaymentMethod(StrEnum):
    CREDIT = "CREDIT"
    DEBIT = "DEBIT"
    MEAL_VOUCHER = "MEAL_VOUCHER"
    FOOD_VOUCHER = "FOOD_VOUCHER"
    DIGITAL_WALLET = "DIGITAL_WALLET"
    PIX = "PIX"
    CASH = "CASH"
    CREDIT_DEBIT = "CREDIT_DEBIT"
    COUPON = "COUPON"
    REDEEM = "REDEEM"
    PREPAID_REDEEM = "PREPAID_REDEEM"
    OTHER = "OTHER"


class DeliveredBy(StrEnum):
    MERCHANT = "MERCHANT"
    MARKETPLACE = "MARKETPLACE"


class TakeoutMode(StrEnum):
    DEFAULT = "DEFAULT"
    PICKUP_AREA = "PICKUP_AREA"


class IndoorMode(StrEnum):
    DEFAULT = "DEFAULT"
    PLACE = "PLACE"
    TAB = "TAB"
    TERMINAL = "TERMINAL"


# ---------------------------------------------------------------- itens


class OrderItemOption(ODModel):
    index: int | None = None
    id: str
    name: str
    externalCode: str
    unit: Lenient[Unit]
    ean: str | None = None
    quantity: Money
    unitPrice: Price
    originalPrice: Price | None = None
    subtotalPrice: Price | None = None
    totalPrice: Price
    specialInstructions: str | None = None


class OrderItemIndoor(ODModel):
    productionPoint: str | None = None


class OrderItem(ODModel):
    id: str
    index: int | None = None
    name: str
    externalCode: str
    unit: Lenient[Unit]
    ean: str | None = None
    quantity: Money
    specialInstructions: str | None = None
    unitPrice: Price
    originalPrice: Price | None = None
    scalePriceApplied: bool = False
    optionsPrice: Price | None = None
    subtotalPrice: Price | None = None
    totalPrice: Price
    indoor: OrderItemIndoor | None = None
    options: list[OrderItemOption] | None = None


# ---------------------------------------------------------------- valores


class OtherFee(ODModel):
    name: str
    type: Lenient[FeeType]
    receivedBy: Lenient[FeeReceiver]
    receiverDocument: str | None = None
    price: Price
    observation: str | None = None


class SponsorshipValue(ODModel):
    name: Lenient[Sponsor]
    amount: Price
    discountCode: str | None = None


class Discount(ODModel):
    amount: Price
    target: Lenient[DiscountTarget]
    targetId: str | None = None
    sponsorshipValues: list[SponsorshipValue]


class OrderTotal(ODModel):
    itemsPrice: Price
    otherFees: Price
    discount: Price
    orderAmount: Price


class PaymentTransaction(ODModel):
    authorizationCode: str | None = None
    acquirerDocument: str | None = None


class PaymentMethodEntry(ODModel):
    value: Money
    currency: CurrencyCode
    type: Lenient[PaymentType]
    method: Lenient[PaymentMethod]
    brand: Lenient[CardBrand] | None = None
    methodInfo: str | None = None
    transaction: PaymentTransaction | None = None
    changeFor: Money | None = None


class Payments(ODModel):
    prepaid: Money
    pending: Money
    methods: list[PaymentMethodEntry]


class TaxInvoice(ODModel):
    issued: bool = False
    taxInvoiceURL: str | None = None


# ---------------------------------------------------------------- cliente e modalidades


class CustomerPhone(ODModel):
    number: str
    extension: str | None = None


class Customer(ODModel):
    id: str
    name: str
    documentNumber: str | None = None
    phone: CustomerPhone
    email: str | None = None
    ordersCountOnMerchant: Money


class OrderSchedule(ODModel):
    scheduledDateTimeStart: DateTime
    scheduledDateTimeEnd: DateTime


class Coordinates(ODModel):
    latitude: Latitude
    longitude: Longitude


class DeliveryAddress(ODModel):
    country: CountryCode
    state: str
    city: str
    district: str
    street: str
    number: str
    complement: str | None = None
    reference: str | None = None
    formattedAddress: str
    postalCode: str
    coordinates: Coordinates


class Delivery(ODModel):
    deliveredBy: Lenient[DeliveredBy]
    deliveryAddress: DeliveryAddress
    estimatedDeliveryDateTime: DateTime
    deliveryDateTime: DateTime | None = None
    pickupCode: str | None = None


class BillingAddress(ODModel):
    country: CountryCode | None = None
    state: str | None = None
    city: str | None = None
    district: str | None = None
    street: str | None = None
    number: str | None = None
    postalCode: str | None = None
    complement: str | None = None


class Takeout(ODModel):
    mode: Lenient[TakeoutMode]
    takeoutDateTime: DateTime
    billingAddress: BillingAddress | None = None


class Indoor(ODModel):
    mode: Lenient[IndoorMode]
    indoorDateTime: DateTime
    place: str | None = None
    tab: str | None = None
    seat: str | None = None
    waiterCode: str | None = None


class OrderMerchant(ODModel):
    id: MerchantId
    name: Annotated[str, Field(max_length=500)]


# ---------------------------------------------------------------- pedido


class Order(ODModel):
    """Pedido completo (resposta de GET /v1/orders/{orderId})."""

    id: str
    type: Lenient[ServiceType]
    displayId: str
    sourceAppId: str | None = None
    salesChannel: str | None = None
    virtualBrand: str | None = None
    category: Lenient[OrderCategory] = OrderCategory.FOOD
    createdAt: DateTime
    lastEvent: Lenient[EventType] | None = None
    orderTiming: Lenient[OrderTiming]
    preparationStartDateTime: DateTime
    merchant: OrderMerchant
    items: list[OrderItem]
    otherFees: list[OtherFee] | None = None
    discounts: list[Discount] | None = None
    total: OrderTotal
    payments: Payments
    taxInvoice: TaxInvoice | None = None
    customer: Customer | None = None
    schedule: OrderSchedule | None = None
    orderPriority: Lenient[Priority] | None = None
    delivery: Delivery | None = None
    takeout: Takeout | None = None
    indoor: Indoor | None = None
    sendPreparing: bool | None = None
    sendDelivered: bool | None = None
    sendPickedUp: bool | None = None
    sendTracking: bool | None = None
    extraInfo: str | None = None


# ---------------------------------------------------------------- corpos das ações (SS → OA)


class OrderConfirmed(ODModel):
    """Corpo de POST /v1/orders/{orderId}/confirm."""

    reason: str | None = None
    createdAt: DateTime
    orderExternalCode: str
    preparationTime: int | None = None


class CancellationCode(StrEnum):
    SYSTEMIC_ISSUES = "SYSTEMIC_ISSUES"
    DUPLICATE_APPLICATION = "DUPLICATE_APPLICATION"
    UNAVAILABLE_ITEM = "UNAVAILABLE_ITEM"
    RESTAURANT_WITHOUT_DELIVERY_PERSON = "RESTAURANT_WITHOUT_DELIVERY_PERSON"
    OUTDATED_MENU = "OUTDATED_MENU"
    ORDER_OUTSIDE_THE_DELIVERY_AREA = "ORDER_OUTSIDE_THE_DELIVERY_AREA"
    BLOCKED_CUSTOMER = "BLOCKED_CUSTOMER"
    OUTSIDE_DELIVERY_HOURS = "OUTSIDE_DELIVERY_HOURS"
    INTERNAL_DIFFICULTIES_OF_THE_RESTAURANT = "INTERNAL_DIFFICULTIES_OF_THE_RESTAURANT"
    RISK_AREA = "RISK_AREA"
    DELIVERY_PROBLEM = "DELIVERY_PROBLEM"


class CancellationMode(StrEnum):
    AUTO = "AUTO"
    MANUAL = "MANUAL"


class RequestCancelled(ODModel):
    """Corpo de POST /v1/orders/{orderId}/requestCancellation."""

    reason: str
    code: CancellationCode
    mode: CancellationMode
    outOfStockItems: Annotated[list[str], Field(max_length=100)] | None = None
    invalidItems: Annotated[list[str], Field(max_length=100)] | None = None


class DenyCode(StrEnum):
    DISH_ALREADY_DONE = "DISH_ALREADY_DONE"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"


class RequestDenied(ODModel):
    """Corpo de POST /v1/orders/{orderId}/denyCancellation."""

    reason: str
    code: DenyCode


class OrderDetailsPatch(ODModel):
    """Corpo de PATCH /v1/orders/{orderId}/details."""

    preparationStartDateTime: DateTime | None = None


class DeliveryConfirmationCode(ODModel):
    """Resposta de POST /v1/orders/{orderId}/validateCode e corpo do webhook confirmationCode."""

    orderId: str
    deliveryCode: str


# ---------------------------------------------------------------- tracking


class VehicleType(StrEnum):
    MOTORBIKE_BAG = "MOTORBIKE_BAG"
    MOTORBIKE_BOX = "MOTORBIKE_BOX"
    CAR = "CAR"
    BICYCLE = "BICYCLE"
    SCOOTER = "SCOOTER"
    VUC = "VUC"


class TrackingEventType(StrEnum):
    PICKUP_ONGOING = "PICKUP_ONGOING"
    ARRIVED_AT_MERCHANT = "ARRIVED_AT_MERCHANT"
    ORDER_PICKED = "ORDER_PICKED"
    DELIVERY_ONGOING = "DELIVERY_ONGOING"
    ARRIVED_AT_CUSTOMER = "ARRIVED_AT_CUSTOMER"
    ORDER_DELIVERED = "ORDER_DELIVERED"
    CANCELLED = "CANCELLED"


class DispatchEventType(StrEnum):
    DELIVERY_ONGOING = "DELIVERY_ONGOING"
    ARRIVED_AT_CUSTOMER = "ARRIVED_AT_CUSTOMER"
    ORDER_DELIVERED = "ORDER_DELIVERED"
    CANCELLED = "CANCELLED"


class DeliveryProblemReason(StrEnum):
    DELIVERYPERSON_OCCURRENCE = "DELIVERYPERSON_OCCURRENCE"
    PAYMENT_PROBLEMS = "PAYMENT_PROBLEMS"
    WRONG_PRODUCT_OR_ITEM = "WRONG_PRODUCT_OR_ITEM"
    ORDER_DELAYED = "ORDER_DELAYED"
    ORDER_DAMAGED_OR_VIOLATED = "ORDER_DAMAGED_OR_VIOLATED"
    CUSTOMER_DID_NOT_PLACE_ORDER = "CUSTOMER_DID_NOT_PLACE_ORDER"
    CUSTOMER_ADDRESS_UNKNOWN = "CUSTOMER_ADDRESS_UNKNOWN"
    ORDER_MISSING_ITEMS = "ORDER_MISSING_ITEMS"
    NOBODY_TO_RECEIVE = "NOBODY_TO_RECEIVE"
    DELIVERYPERSON_WAITING_PAYMENT_FOR_ALREADY_PAID_ORDER = (
        "DELIVERYPERSON_WAITING_PAYMENT_FOR_ALREADY_PAID_ORDER"
    )
    ORDER_DELIVERED_WITHOUT_PAYMENT = "ORDER_DELIVERED_WITHOUT_PAYMENT"
    FRAUD_OR_THEFT = "FRAUD_OR_THEFT"


class TrackingEvent(ODModel):
    type: TrackingEventType
    message: str | None = None
    datetime: DateTime


class DispatchEvent(ODModel):
    type: DispatchEventType
    message: str | None = None
    datetime: DateTime


class DeliveryProblem(ODModel):
    reason: DeliveryProblemReason
    message: str | None = None
    datetime: DateTime


class Vehicle(ODModel):
    type: Annotated[list[VehicleType], Field(max_length=10)]
    licencePlate: str | None = None


class DispatchEta(ODModel):
    deliveryEtaInMinutes: int | None = None
    deliveryEtaDatetime: DateTime | None = None
    maxDeliveryTime: DateTime | None = None


class TrackingEta(DispatchEta):
    pickupEtaInMinutes: int | None = None
    pickupEtaDatetime: DateTime | None = None


class DeliveryPerson(ODModel):
    id: str | None = None
    name: str | None = None
    pictureURL: str | None = None


class LastAddress(ODModel):
    country: CountryCode | None = None
    state: str | None = None
    city: str | None = None
    district: str | None = None
    street: str | None = None
    postalCode: str | None = None
    distanceToPickup: str
    distanceToDelivery: str
    timestamp: DateTime


class GeoLocalization(ODModel):
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    lastAddress: LastAddress | None = None


class DeliveryTrackingInfoDispatch(ODModel):
    event: DispatchEvent | None = None
    problem: DeliveryProblem | None = None
    vehicle: Vehicle | None = None
    eta: DispatchEta | None = None
    deliveryPerson: DeliveryPerson | None = None
    externalTrackingURL: str | None = None


class DeliveryTrackingInfo(ODModel):
    event: TrackingEvent | None = None
    problem: DeliveryProblem | None = None
    vehicle: Vehicle | None = None
    eta: TrackingEta | None = None
    deliveryPerson: DeliveryPerson | None = None
    geoLocalization: GeoLocalization | None = None
    externalTrackingURL: str | None = None


class OrderDispatched(ODModel):
    """Corpo de POST /v1/orders/{orderId}/dispatch."""

    deliveryTrackingInfo: DeliveryTrackingInfoDispatch | None = None


class OrderTracking(ODModel):
    """Corpo de POST /v1/orders/{orderId}/tracking."""

    deliveryTrackingInfo: DeliveryTrackingInfo
