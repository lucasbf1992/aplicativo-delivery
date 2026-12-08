"""Templates Jinja2 do /admin (autoescape ligado: dado vindo da OA é sempre escapado)."""

from pathlib import Path
from urllib.parse import quote

from fastapi import Request
from fastapi.responses import Response
from fastapi.templating import Jinja2Templates

DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=DIR / "templates")
# Id vindo de dados (JSON, OA) em URL: "/", "?" e "#" não podem quebrar o caminho.
templates.env.filters["segmento"] = lambda valor: quote(str(valor), safe="")


def _dinheiro(valor) -> str:
    """Valor em reais: aceita número ou o Price da spec ({value, currency}). Ex.: R$ 117,80."""
    if isinstance(valor, dict):
        valor = valor.get("value")
    if not isinstance(valor, int | float):
        return "—"
    texto = f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {texto}"


templates.env.filters["dinheiro"] = _dinheiro


def pagina(
    request: Request, modelo: str, status: int = 200, logado: bool = True, **contexto
) -> Response:
    return templates.TemplateResponse(
        request, modelo, {"logado": logado, **contexto}, status_code=status
    )
