"""Corpos de requisição do ERP para o merchant. Os objetos do cardápio usam direto os schemas da
spec (app/schemas/opendelivery/merchant.py); aqui só ficam os campos próprios do merchant."""

from app.schemas.opendelivery.common import MerchantId, ODModel, Status
from app.schemas.opendelivery.merchant import BasicInfo


class MerchantDados(ODModel):
    status: Status = Status.AVAILABLE
    TTL: int = 3600
    basicInfo: BasicInfo


class MerchantNovo(MerchantDados):
    # Se omitido, o ERP gera "<CNPJ>-<uuid>", no mesmo padrão do seed.
    id: MerchantId | None = None
