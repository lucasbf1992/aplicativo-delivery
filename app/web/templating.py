"""Templates Jinja2 do /admin (autoescape ligado: dado vindo da OA é sempre escapado)."""

from pathlib import Path

from fastapi import Request
from fastapi.responses import Response
from fastapi.templating import Jinja2Templates

DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=DIR / "templates")


def pagina(
    request: Request, modelo: str, status: int = 200, logado: bool = True, **contexto
) -> Response:
    return templates.TemplateResponse(
        request, modelo, {"logado": logado, **contexto}, status_code=status
    )
