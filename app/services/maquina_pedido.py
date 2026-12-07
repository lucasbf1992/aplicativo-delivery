"""Máquina de estados do pedido do lado do ERP (Software Service). Tabela de dados, sem I/O.

O status de andamento do pedido é o último evento que NÃO é de cancelamento (a OA grava todo
evento em `lastEvent`, inclusive os de cancelamento). Eventos de cancelamento só definem o estado do
cancelamento: aceitar e negar valem quando há um pedido de cancelamento aguardando resposta.

Esta checagem só evita chamar a OA para uma ação que ela recusaria; quem decide é a OA (regra em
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
# Eventos de cancelamento: não mudam o andamento do pedido.
CANCELAMENTO = frozenset(
    {
        "CANCELLATION_REQUESTED",
        "CANCELLATION_REQUEST_DENIED",
        "CANCELLED_DENIED",
        "ORDER_CANCELLATION_REQUEST",
    }
)
# Cancelamento já decidido com "não": o pedido segue ativo, mas não pode mais ser cancelado.
CANCELAMENTO_NEGADO = ("CANCELLED_DENIED", "CANCELLATION_REQUEST_DENIED")


def andamento_de(ultimo: str | None, tipos: list[str], anterior: str | None = None) -> str | None:
    """Andamento do pedido. `ultimo` é o lastEvent atual; `tipos` são os eventos gravados, em
    ordem; `anterior` é o andamento já gravado no pedido.

    Se o último evento não é de cancelamento, ele é o andamento. Senão, vale o `anterior`: o último
    andamento que o ERP viu, inclusive os que ele pediu (esses não chegam como evento). Sem ele, o
    último evento de andamento do histórico. CANCELLED conta como andamento: é final."""
    if ultimo and ultimo not in CANCELAMENTO:
        return ultimo
    if anterior:
        return anterior
    for tipo in reversed(tipos):
        if tipo not in CANCELAMENTO:
            return tipo
    return None


def cancelamento_de(ultimo: str | None, tipos: list[str]) -> str | None:
    """Estado do cancelamento: o último evento de cancelamento, mesmo que o pedido tenha avançado.

    O lastEvent da OA pode ser de andamento (READY_FOR_PICKUP, por exemplo) enquanto o pedido de
    cancelamento ainda espera resposta. Por isso o histórico é que manda."""
    if ultimo in CANCELAMENTO:
        return ultimo
    for tipo in reversed(tipos):
        if tipo in CANCELAMENTO:
            return tipo
    return None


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
ACOES_DE_CANCELAMENTO = ("requestCancellation", "acceptCancellation", "denyCancellation")


def alcancado(
    acao: str, dados: dict, andamento: str | None, cancelamento: str | None = None
) -> bool:
    """O pedido já está no status que a ação produziria (lastEvent, andamento ou cancelamento)."""
    destino = REGRAS[acao].destino
    return dados.get("lastEvent") == destino or andamento == destino or cancelamento == destino


def verificar(
    acao: str,
    dados: dict,
    andamento: str | None = None,
    cancelamento: str | None = None,
) -> bool:
    """Confere se a ação vale agora.

    Devolve True se o pedido já está no status que a ação produziria (repetição: idempotente, não
    chama a OA). Devolve False se a ação vale e deve ser enviada. Levanta TransicaoInvalida caso
    contrário. `andamento` e `cancelamento` default: derivados do próprio lastEvent (sem histórico).
    """
    if andamento is None:
        andamento = andamento_de(dados.get("lastEvent"), [])
    if cancelamento is None:
        cancelamento = cancelamento_de(dados.get("lastEvent"), [])
    if alcancado(acao, dados, andamento, cancelamento):
        return True
    if acao in ACOES_DE_CANCELAMENTO:
        _verificar_cancelamento(acao, andamento, cancelamento)
        return False
    regra = REGRAS[acao]
    if andamento not in regra.origens:
        raise TransicaoInvalida(f"ação {acao} não permitida para o pedido em {andamento}")
    if not regra.exige(dados):
        raise TransicaoInvalida(regra.motivo or f"ação {acao} não permitida neste pedido")
    return False


def _verificar_cancelamento(acao: str, andamento: str | None, cancelamento: str | None) -> None:
    if acao == "requestCancellation":
        if cancelamento in CANCELAMENTO_NEGADO:
            raise TransicaoInvalida("o cancelamento deste pedido já foi negado")
        if cancelamento == "ORDER_CANCELLATION_REQUEST":
            raise TransicaoInvalida("há um pedido de cancelamento do cliente aguardando resposta")
        if andamento not in ATIVOS:
            raise TransicaoInvalida(f"ação {acao} não permitida para o pedido em {andamento}")
        return
    if cancelamento != "ORDER_CANCELLATION_REQUEST":
        raise TransicaoInvalida("não há pedido de cancelamento aguardando esta resposta")


def verificar_rastreio(dados: dict, andamento: str | None = None) -> None:
    """tracking só vale quando a loja pediu (sendTracking) e o pedido está em andamento."""
    andamento = andamento or andamento_de(dados.get("lastEvent"), [])
    if dados.get("sendTracking") is not True:
        raise TransicaoInvalida("a loja não pediu tracking (sendTracking)")
    if andamento not in ATIVOS:
        raise TransicaoInvalida(f"tracking não vale para o pedido em {andamento}")


def verificar_codigo(dados: dict) -> None:
    """validateCode é da entrega: só para pedido DELIVERY."""
    if dados.get("type") != "DELIVERY":
        raise TransicaoInvalida("validateCode só se aplica a pedido DELIVERY")


def disponiveis(
    dados: dict,
    andamento: str | None,
    cancelamento: str | None,
    candidatas: tuple[str, ...],
) -> list[str]:
    """Ações de `candidatas` que valem agora: a máquina aceita e o pedido ainda não está nelas."""
    saida = []
    for acao in candidatas:
        try:
            if not verificar(acao, dados, andamento, cancelamento):
                saida.append(acao)
        except TransicaoInvalida:
            pass
    return saida
