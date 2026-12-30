from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.agent.router import router as agent_router
from app.catalog.open_data import router as open_data_router
from app.catalog.photos import PHOTOS
from app.catalog.router import router as catalog_router
from app.cosmetics.router import router as cosmetics_router
from app.order.orders import router as payment_router
from app.order.router import router as order_router
from app.outfit.router import router as outfit_router
from app.reco.router import router as reco_router
from app.reco.storefront import router as storefront_router
from app.search.router import router as search_router
from app.shop.router import router as shop_router
from app.trend.router import router as trend_router
from app.tryon.clothes import router as clothes_router
from app.tryon.person import router as person_router
from app.tryon.router import router as tryon_router

app = FastAPI(title="TrendFit")
app.include_router(catalog_router, prefix="/api")
app.include_router(open_data_router, prefix="/api")
app.include_router(search_router, prefix="/api")
app.include_router(agent_router, prefix="/api")
app.include_router(shop_router, prefix="/api")
app.include_router(order_router, prefix="/api")
app.include_router(payment_router, prefix="/api")
app.include_router(outfit_router, prefix="/api")
app.include_router(reco_router, prefix="/api")
app.include_router(storefront_router, prefix="/api")
app.include_router(tryon_router, prefix="/api")
app.include_router(person_router, prefix="/api")
app.include_router(clothes_router, prefix="/api")
app.include_router(trend_router, prefix="/api")
app.include_router(cosmetics_router, prefix="/api")
# 직접 그린 가상 얼굴
app.mount(
    "/api/faces", StaticFiles(directory=Path(__file__).parent / "tryon" / "faces")
)
# 직접 그린 가상 상품 그림. 출처는 catalog/images/README.md
app.mount(
    "/api/product-images",
    StaticFiles(directory=Path(__file__).parent / "catalog" / "images"),
)
# 공급처에서 받은 사진. 가져오기를 돌리기 전에는 폴더가 없다
app.mount("/api/product-photos", StaticFiles(directory=PHOTOS, check_dir=False))


@app.exception_handler(RequestValidationError)
def hide_input(request: Request, error: RequestValidationError) -> JSONResponse:
    """기본 422 응답은 보낸 값을 그대로 돌려줘서 비밀번호가 실린다. 위치와 이유만 준다."""
    detail = [{k: e[k] for k in ("type", "loc", "msg")} for e in error.errors()]
    return JSONResponse({"detail": detail}, status_code=422)
