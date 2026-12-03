"""Schemas do módulo Merchant (resposta de GET /v1/merchant e APIs relacionadas)."""

from enum import StrEnum
from typing import Annotated, Any

from pydantic import Field

from app.schemas.opendelivery.common import (
    Address,
    CardBrand,
    ContactPhones,
    DateTime,
    Image,
    ImageWithType,
    ItemPrice,
    Latitude,
    Longitude,
    MerchantId,
    ODModel,
    OrderTiming,
    Price,
    Priority,
    ServiceType,
    Status,
    Unit,
)


class MerchantType(StrEnum):
    RESTAURANT = "RESTAURANT"


class MerchantCategory(StrEnum):
    BURGERS = "BURGERS"
    PIZZA = "PIZZA"
    FAST_FOOD = "FAST_FOOD"
    HOT_DOG = "HOT_DOG"
    JAPANESE = "JAPANESE"
    DESSERTS = "DESSERTS"
    AMERICAN = "AMERICAN"
    ICE_CREAM = "ICE_CREAM"
    BBQ = "BBQ"
    SANDWICH = "SANDWICH"
    MEXICAN = "MEXICAN"
    BRAZILIAN = "BRAZILIAN"
    PASTRY = "PASTRY"
    ARABIAN = "ARABIAN"
    COMFORT_FOOD = "COMFORT_FOOD"
    VEGETARIAN = "VEGETARIAN"
    VEGAN = "VEGAN"
    BAKERY = "BAKERY"
    HEALTHY = "HEALTHY"
    ITALIAN = "ITALIAN"
    CHINESE = "CHINESE"
    JUICE_SMOOTHIES = "JUICE_SMOOTHIES"
    SEAFOOD = "SEAFOOD"
    CAFE = "CAFE"
    SALADS = "SALADS"
    COFFEE_TEA = "COFFEE_TEA"
    PASTA = "PASTA"
    BREAKFAST_BRUNCH = "BREAKFAST_BRUNCH"
    LATIN_AMERICAN = "LATIN_AMERICAN"
    CONVENIENCE = "CONVENIENCE"
    PUB = "PUB"
    HAWAIIAN = "HAWAIIAN"
    EUROPEAN = "EUROPEAN"
    FAMILY_MEALS = "FAMILY_MEALS"
    FRENCH = "FRENCH"
    INDIAN = "INDIAN"
    PORTUGUESE = "PORTUGUESE"
    SPANISH = "SPANISH"
    GOURMET = "GOURMET"
    KIDS_FRIENDLY = "KIDS_FRIENDLY"
    SOUTH_AMERICAN = "SOUTH_AMERICAN"
    SPECIALTY_FOODS = "SPECIALTY_FOODS"
    ARGENTINIAN = "ARGENTINIAN"
    PREMIUM = "PREMIUM"
    AFFORDABLE_MEALS = "AFFORDABLE_MEALS"


class Weekday(StrEnum):
    MONDAY = "MONDAY"
    TUESDAY = "TUESDAY"
    WEDNESDAY = "WEDNESDAY"
    THURSDAY = "THURSDAY"
    FRIDAY = "FRIDAY"
    SATURDAY = "SATURDAY"
    SUNDAY = "SUNDAY"


class ScheduleWindow(StrEnum):
    MIN_15 = "15_MINUTES"
    MIN_30 = "30_MINUTES"
    MIN_45 = "45_MINUTES"
    MIN_60 = "60_MINUTES"
    MIN_90 = "90_MINUTES"
    MIN_120 = "120_MINUTES"


class PriceMethod(StrEnum):
    SUM = "SUM"
    MAX = "MAX"
    AVG = "AVG"


class Allergen(StrEnum):
    ALMONDS = "ALMONDS"
    ALPHA_ISOMETHYL_IONONE = "ALPHA_ISOMETHYL_IONONE"
    ALCOHOL = "ALCOHOL"
    AMYL_CINNAMAL = "AMYL_CINNAMAL"
    ANISE_ALCOHOL = "ANISE_ALCOHOL"
    BARLEY = "BARLEY"
    BENZYL_ALCOHOL = "BENZYL_ALCOHOL"
    BENZYL_BENZOATE = "BENZYL_BENZOATE"
    BENZYL_CINNAMATE = "BENZYL_CINNAMATE"
    BENZYL_SALICYLATE = "BENZYL_SALICYLATE"
    BRAZIL_NUTS = "BRAZIL_NUTS"
    BUTYLPHENYL_METHYLPROPIONATE = "BUTYLPHENYL_METHYLPROPIONATE"
    CARROTS = "CARROTS"
    CASHEW_NUTS = "CASHEW_NUTS"
    CELERY = "CELERY"
    CEREALS_CONTAINING_GLUTEN = "CEREALS_CONTAINING_GLUTEN"
    CINNAMAL = "CINNAMAL"
    CINNAMYL_ALCOHOL = "CINNAMYL_ALCOHOL"
    CITRAL = "CITRAL"
    CITRONELLOL = "CITRONELLOL"
    COCOA = "COCOA"
    CORIANDER = "CORIANDER"
    CORN = "CORN"
    COUMARIN = "COUMARIN"
    CRUSTACEANS = "CRUSTACEANS"
    EGGS = "EGGS"
    EUGENOL = "EUGENOL"
    EVERNIA_FURFURACEA = "EVERNIA_FURFURACEA"
    EVERNIA_PRUNASTRI = "EVERNIA_PRUNASTRI"
    FARNESOL = "FARNESOL"
    FISH = "FISH"
    GERANIOL = "GERANIOL"
    GLUTEN = "GLUTEN"
    HAZELNUTS = "HAZELNUTS"
    HEXYL_CINNAMAL = "HEXYL_CINNAMAL"
    HYDROXYCITRONELLAL = "HYDROXYCITRONELLAL"
    KAMUT = "KAMUT"
    LACTOSE = "LACTOSE"
    LUPINE = "LUPINE"
    MACADAMIA_NUTS = "MACADAMIA_NUTS"
    METHYL_2_OCTYNOATE = "METHYL_2_OCTYNOATE"
    MILK = "MILK"
    MOLLUSCS = "MOLLUSCS"
    MUSTARD = "MUSTARD"
    NO_DECLARED_ALLERGENS = "NO_DECLARED_ALLERGENS"
    OAT = "OAT"
    PEANUTS = "PEANUTS"
    PEAS = "PEAS"
    PECAN_NUTS = "PECAN_NUTS"
    PISTACHIOS = "PISTACHIOS"
    POD_FRUITS = "POD_FRUITS"
    QUEENSLAND_NUTS = "QUEENSLAND_NUTS"
    RYE = "RYE"
    SESAME_SEEDS = "SESAME_SEEDS"
    SOYBEANS = "SOYBEANS"
    SPELT = "SPELT"
    SULPHUR_DIOXIDE = "SULPHUR_DIOXIDE"
    TREE_NUTS = "TREE_NUTS"
    TREE_NUT_TRACES = "TREE_NUT_TRACES"
    WALNUTS = "WALNUTS"
    WHEAT = "WHEAT"


class SuitableDiet(StrEnum):
    DIABETIC = "DIABETIC"
    GLUTEN_FREE = "GLUTEN_FREE"
    HALAL = "HALAL"
    HINDU = "HINDU"
    KOSHER = "KOSHER"
    LOW_CALORIE = "LOW_CALORIE"
    LOW_FAT = "LOW_FAT"
    LOW_LACTOSE = "LOW_LACTOSE"
    LOW_SALT = "LOW_SALT"
    VEGAN = "VEGAN"
    VEGETARIAN = "VEGETARIAN"


# ---------------------------------------------------------------- informações básicas


class BasicInfo(ODModel):
    name: Annotated[str, Field(max_length=500)]
    document: Annotated[str, Field(pattern=r"^\d{14}$")]
    corporateName: Annotated[str, Field(max_length=500)]
    description: str
    averageTicket: float | None = None
    averagePreparationTime: float
    minOrderValue: Price
    merchantType: MerchantType
    merchantCategories: list[MerchantCategory]
    address: Address
    contactEmails: list[str]
    contactPhones: ContactPhones
    logoImage: Image
    bannerImage: Image | None = None
    createdAt: DateTime | None = None
    acceptedCards: list[CardBrand] | None = None


# ---------------------------------------------------------------- horários

# A spec usa `format: time` com exemplos como "10:00:00.000Z". Guardamos como texto
# para não reformatar o que o lojista cadastrou.
TimeString = Annotated[str, Field(pattern=r"^\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?$")]


class TimePeriods(ODModel):
    startTime: TimeString
    endTime: TimeString


class Hours(ODModel):
    dayOfWeek: list[Weekday]
    timePeriods: TimePeriods


class HolidayHours(ODModel):
    date: str
    timePeriods: TimePeriods


class ServiceHours(ODModel):
    id: str
    weekHours: list[Hours]
    holidayHours: list[HolidayHours] | None = None


# ---------------------------------------------------------------- área de entrega


class GeoCoordinate(ODModel):
    latitude: Latitude
    longitude: Longitude


class Polygon(ODModel):
    geoCoordinates: list[GeoCoordinate]
    price: Price | None = None
    estimateDeliveryTime: int | None = None


class ExclusionPolygon(ODModel):
    geoCoordinates: list[GeoCoordinate]


class Radius(ODModel):
    size: int
    price: Price | None = None
    estimateDeliveryTime: int | None = None


class GeoRadius(ODModel):
    geoMidpointLatitude: Latitude
    geoMidpointLongitude: Longitude
    radius: list[Radius]


class ServiceArea(ODModel):
    id: str
    polygon: list[Polygon] | None = None
    geoRadius: GeoRadius | None = None
    exclusionAreaPolygon: list[ExclusionPolygon] | None = None


# ---------------------------------------------------------------- serviços


class Schedule(ODModel):
    scheduleTimeWindow: ScheduleWindow
    scheduleStartWindow: ScheduleWindow
    scheduleEndWindow: ScheduleWindow


class ServiceTiming(ODModel):
    timing: list[OrderTiming] = [OrderTiming.INSTANT]
    schedule: Schedule | None = None


class Service(ODModel):
    id: str
    status: Status
    serviceType: ServiceType
    serviceTiming: ServiceTiming | None = None
    servicePriority: list[Priority] | None = None
    menuId: str
    targetAppId: str | None = None
    serviceArea: ServiceArea | None = None
    serviceHours: ServiceHours


# ---------------------------------------------------------------- cardápio


class Menu(ODModel):
    id: str
    name: Annotated[str, Field(max_length=500)]
    description: str | None = None
    externalCode: str
    disclaimer: str | None = None
    disclaimerURL: str | None = None
    categoryId: list[str]


class Category(ODModel):
    id: str
    index: int
    name: Annotated[str, Field(max_length=150)]
    description: str | None = None
    image: Image | None = None
    externalCode: str
    status: Status
    availabilityId: list[str] | None = None
    itemOfferId: list[str] | None = None


class NutritionalInfo(ODModel):
    description: str
    calories: Annotated[
        str, Field(pattern=r"^[0-9]+(\.[0-9]+)? ?(- ?[0-9]+(\.[0-9]+)?)? [a-zA-Z]+$")
    ]
    allergen: list[Allergen] | None = None
    additives: list[str] | None = None
    suitableDiet: list[SuitableDiet] | None = None
    isAlcoholic: bool | None = None


class Item(ODModel):
    id: str
    name: Annotated[str, Field(max_length=150)]
    description: str
    externalCode: str
    status: Status = Status.AVAILABLE
    image: Image | None = None
    images: Annotated[list[ImageWithType], Field(max_length=2)] | None = None
    nutritionalInfo: NutritionalInfo | None = None
    serving: int | None = None
    unit: Unit
    ean: str | None = None


class ItemOffer(ODModel):
    id: str
    itemId: str
    index: int
    status: Status = Status.AVAILABLE
    price: ItemPrice
    availabilityId: list[str] | None = None
    optionGroupsId: list[str] | None = None


class Option(ODModel):
    id: str
    itemId: str | None = None
    index: int | None = None
    status: Status = Status.AVAILABLE
    price: ItemPrice | None = None
    maxPermitted: int | None = None


class OptionGroup(ODModel):
    id: str
    index: int
    name: Annotated[str, Field(max_length=150)]
    description: str | None = None
    externalCode: str
    status: Status
    minPermitted: int
    maxPermitted: int
    priceMethod: PriceMethod = PriceMethod.SUM
    options: list[Option] | None = None


class Availability(ODModel):
    id: str
    startDate: str | None = None
    endDate: str | None = None
    hours: list[Hours]


# ---------------------------------------------------------------- merchant


class Merchant(ODModel):
    """Resposta de GET /v1/merchant (schema `Merchant` da spec)."""

    lastUpdate: DateTime
    TTL: Annotated[int, Field(ge=500, le=86400)]
    id: MerchantId
    status: Status
    basicInfo: BasicInfo
    services: list[Service]
    menus: list[Menu]
    categories: list[Category]
    itemOffers: list[ItemOffer]
    items: list[Item]
    optionGroups: list[OptionGroup] | None = None
    availabilities: list[Availability] | None = None


# ---------------------------------------------------------------- APIs de merchant na OA


class MerchantUpdate(ODModel):
    """Corpo de POST /v1/menuUpdated (SS → OA).

    - corpo vazio: a OA relê GET /v1/merchant;
    - só `merchantStatus`: abre/fecha a loja;
    - `entityType` + `updatedObjects`: atualização parcial dos objetos enviados.
    """

    merchantStatus: Status | None = None
    entityType: str | None = None
    updatedObjects: list[dict[str, Any]] | None = None


class MerchantProcessingStatus(StrEnum):
    SUCCESS = "SUCCESS"
    PROCESSING = "PROCESSING"
    FAIL = "FAIL"


class MerchantStatus(ODModel):
    """Resposta de GET /v1/merchantStatus?merchantId=... (OA)."""

    lastRead: DateTime
    status: MerchantProcessingStatus | str
    moreInfo: str | None = None


class GetMerchantURL(ODModel):
    baseURL: str
    apiKey: str | None = None


class MerchantAPIInfo(ODModel):
    """Corpo e resposta de PUT /v1/merchantOnboarding?merchantId=... (SS → OA)."""

    getMerchantURL: GetMerchantURL | None = None
    ordersWebhookURL: str | None = None
    orderingAppMerchantId: str | None = None


class ServiceHoursStatus(ODModel):
    weekHours: list[Hours] | None = None
    holidayHours: list[HolidayHours] | None = None


class ServiceAvailability(ODModel):
    id: str | None = None
    serviceType: str | None = None
    serviceHours: list[ServiceHoursStatus] | None = None


class MerchantAvailability(ODModel):
    """Resposta de GET /v1/merchant/{id}/status (OA)."""

    status: Status | str | None = None
    services: list[ServiceAvailability] | None = None
    orderingAppMerchantId: str | None = None
