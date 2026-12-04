"""Corpos de requisição do ERP para integrações com OAs e para vínculos merchant × OA."""

from typing import Annotated

from pydantic import Field

from app.schemas.opendelivery.common import ODModel


class IntegracaoDados(ODModel):
    """Uma OA com a qual o ERP conversa (cadastro e substituição usam o mesmo corpo)."""

    nome: Annotated[str, Field(min_length=1, max_length=100)]
    base_url: Annotated[str, Field(pattern=r"^https?://[^\s]+$", max_length=300)]
    app_id: Annotated[str, Field(min_length=1, max_length=100)]
    polling_ativo: bool = False


class VinculoNovo(ODModel):
    """Vínculo de um merchant com uma OA; as credenciais OAuth são as dadas pela OA para ele."""

    integration_id: Annotated[str, Field(min_length=1, max_length=36)]
    client_id: Annotated[str, Field(min_length=1, max_length=200)]
    client_secret: Annotated[str, Field(min_length=1, max_length=500)]
