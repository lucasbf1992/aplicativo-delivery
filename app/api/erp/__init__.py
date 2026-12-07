from app.api.erp.integracoes import router as integracoes_router
from app.api.erp.merchants import router
from app.api.erp.pedidos import eventos_router
from app.api.erp.pedidos import router as pedidos_router

__all__ = ["eventos_router", "integracoes_router", "pedidos_router", "router"]
