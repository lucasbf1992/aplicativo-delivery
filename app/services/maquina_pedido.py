"""Máquina de estados do pedido do lado do ERP (Software Service). Tabela de dados, sem I/O.

O status do pedido é o `lastEvent` que a OA devolve em GET /v1/orders/{id}. Esta checagem só evita
chamar a OA para uma ação que ela recusaria; quem decide continua sendo a OA (ver a regra da OA em
app/services/state_machine.py do projeto order-application-open-delivery).
"""

from collections.abc import Callable
from dataclasses import dataclass


class TransicaoInvalida(Exception):
    """Ação não vale para o status ou o tipo atual do pedido. Não chega a ser enviada à OA."""


# Status que a OA pode informar como último evento.
ATIVOS = (
    "CREATED",
    "CONFIRMED",
    "PREPARING",
    "READY_FOR_PICKUP",
    "DISPATCHED",
    "PICKED_UP",
    "DELIVERED",
)
FINAIS = ("CONCLUDED", "CANCELLED", "CANCELLED_DENIED")


def _pede(flag: str) -> Callable[[dict], bool]:
    """Ação opcional: só vale quando a loja pediu (flag `send*` do pedido)."""
    return lambda dados: dados.get(flag) is True


def _entrega(dados: dict) -> bool:
    return dados.get("type") == "DELIVERY"


@dataclass(frozen=True)
class Regra:
    destino: str
    origens: tuple[str, ...]
    exige: Callable[[dict], bool] = lambda dados: True
    motivo: str = ""


REGRAS: dict[str, Regra] = {
    "confirm": Regra("CONFIRMED", ("CREATED",)),
    "preparing": Regra(
        "PREPARING", ("CONFIRMED",), _pede("sendPreparing"), "a loja não pediu preparing"
    ),
    "readyForPickup": Regra("READY_FOR_PICKUP", ("CONFIRMED", "PREPARING")),
    "dispatch": Regra(
        "DISPATCHED",
        ("CONFIRMED", "PREPARING", "READY_FOR_PICKUP"),
        _entrega,
        "dispatch só se aplica a pedido DELIVERY",
    ),
    "pickedUp": Regra(
        "PICKED_UP", ("READY_FOR_PICKUP",), _pede("sendPickedUp"), "a loja não pediu pickedUp"
    ),
    "delivered": Regra(
        "DELIVERED", ("DISPATCHED",), _pede("sendDelivered"), "a loja não pediu delivered"
    ),
    "requestCancellation": Regra("CANCELLATION_REQUESTED", ATIVOS),
    "acceptCancellation": Regra("CANCELLED", ("ORDER_CANCELLATION_REQUEST",)),
    "denyCancellation": Regra("CANCELLED_DENIED", ("ORDER_CANCELLATION_REQUEST",)),
}


def situacao(dados: dict) -> str | None:
    """Status atual do pedido, segundo o último evento informado pela OA."""
    return dados.get("lastEvent")


def verificar(acao: str, dados: dict) -> bool:
    """Confere se a ação vale agora.

    Devolve True se o pedido já está no status que a ação produziria (repetição: idempotente, não
    chama a OA). Devolve False se a ação vale e deve ser enviada. Levanta TransicaoInvalida caso
    contrário.
    """
    regra = REGRAS[acao]
    status = situacao(dados)
    if status == regra.destino:
        return True
    if status not in regra.origens:
        raise TransicaoInvalida(f"ação {acao} não permitida para o pedido em {status}")
    if not regra.exige(dados):
        raise TransicaoInvalida(regra.motivo or f"ação {acao} não permitida neste pedido")
    return False


ESTADOS_DE_ENTREGA = ATIVOS


def verificar_rastreio(dados: dict) -> None:
    """tracking só vale quando a loja pediu (sendTracking) e o pedido está em andamento."""
    if dados.get("sendTracking") is not True:
        raise TransicaoInvalida("a loja não pediu tracking (sendTracking)")
    if situacao(dados) not in ESTADOS_DE_ENTREGA:
        raise TransicaoInvalida(f"tracking não vale para o pedido em {situacao(dados)}")


def verificar_codigo(dados: dict) -> None:
    """validateCode é da entrega: só para pedido DELIVERY."""
    if dados.get("type") != "DELIVERY":
        raise TransicaoInvalida("validateCode só se aplica a pedido DELIVERY")
