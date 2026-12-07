"""Leitura de formulários do /admin e tradução de erros de validação para texto de tela."""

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
        return [
            f"{'.'.join(str(parte) for parte in item['loc'])}: {item['msg']}"
            for item in erro.errors()
        ]
    return [str(erro)]


def hora(valor: str) -> str:
    """ "18:00" vira "18:00:00", o formato da spec."""
    valor = valor.strip()
    return valor if len(valor) == 8 else f"{valor}:00"
