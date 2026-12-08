"""Leitura de formulários do /admin e tradução de erros de validação para texto de tela."""

import math

from fastapi import Request
from pydantic import ValidationError

from app.services import catalogo


async def campos(request: Request) -> dict[str, str]:
    """Campos de texto do formulário (arquivos ficam de fora)."""
    formulario = await request.form()
    return {chave: valor for chave, valor in formulario.items() if isinstance(valor, str)}


async def listas(request: Request, nome: str) -> list[str]:
    """Valores de um campo que aceita várias escolhas (checkbox ou select múltiplo)."""
    formulario = await request.form()
    return [valor for valor in formulario.getlist(nome) if isinstance(valor, str)]


def mensagens(erro: Exception) -> list[str]:
    """Texto para a tela: erros do catálogo, do schema Open Delivery ou de regra."""
    if isinstance(erro, catalogo.CatalogoInvalido):
        return list(erro.erros)
    if isinstance(erro, ValidationError):
        return [_linha_de_erro(item) for item in erro.errors()]
    return [str(erro)]


# Tipos de erro do pydantic mais comuns, em português; os demais usam a mensagem original.
_TIPOS = {
    "missing": "campo obrigatório ausente",
    "dict_type": "deveria ser um objeto (chave e valor)",
    "list_type": "deveria ser uma lista",
    "string_type": "deveria ser um texto",
    "int_type": "deveria ser um número inteiro",
    "float_type": "deveria ser um número",
    "bool_type": "deveria ser verdadeiro ou falso",
    "string_too_short": "texto curto demais",
    "string_too_long": "texto longo demais",
    "string_pattern_mismatch": "formato inválido",
    "greater_than_equal": "valor abaixo do mínimo permitido",
    "less_than_equal": "valor acima do máximo permitido",
    "literal_error": "valor não permitido",
    "enum": "valor não permitido",
    "extra_forbidden": "campo não existe na spec",
    "too_short": "lista com poucos itens",
}


def _linha_de_erro(item: dict) -> str:
    """Caminho do campo (ex.: services.0.serviceType) e o motivo em português."""
    caminho = ".".join(str(parte) for parte in item["loc"] if parte != "body") or "dados"
    motivo = _TIPOS.get(item["type"], item["msg"])
    return f"{caminho}: {motivo}"


def faltando(f: dict[str, str], *nomes: str) -> list[str]:
    """Campos obrigatórios que não vieram ou vieram vazios."""
    return [f"campo obrigatório ausente: {n}" for n in nomes if not f.get(n, "").strip()]


def url_http(valor: str, rotulo: str) -> str:
    """URL que vai para a OA ou para a tela: só http ou https (sem javascript:)."""
    valor = valor.strip()
    if valor and not valor.startswith(("http://", "https://")):
        raise ValueError(f"{rotulo} precisa começar com http:// ou https://")
    return valor


def inteiro_positivo(valor: str, rotulo: str) -> int:
    try:
        numero_ = int(valor)
    except ValueError:
        raise ValueError(f"{rotulo} precisa ser um número inteiro") from None
    if numero_ <= 0:
        raise ValueError(f"{rotulo} precisa ser maior que zero")
    return numero_


def numero(valor: str, rotulo: str) -> float:
    try:
        numero_ = float(valor)
    except ValueError:
        raise ValueError(f"{rotulo} precisa ser um número") from None
    if not math.isfinite(numero_):
        raise ValueError(f"{rotulo} precisa ser um número finito")
    return numero_


def hora(valor: str) -> str:
    """ "18:00" vira "18:00:00", o formato da spec."""
    valor = valor.strip()
    return valor if len(valor) == 8 else f"{valor}:00"
