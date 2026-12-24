from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.catalog.router import router as catalog_router
from app.shop.router import router as shop_router

app = FastAPI(title="TrendFit")
app.include_router(catalog_router, prefix="/api")
app.include_router(shop_router, prefix="/api")


@app.exception_handler(RequestValidationError)
def hide_input(request: Request, error: RequestValidationError) -> JSONResponse:
    """기본 422 응답은 보낸 값을 그대로 돌려줘서 비밀번호가 실린다. 위치와 이유만 준다."""
    detail = [{k: e[k] for k in ("type", "loc", "msg")} for e in error.errors()]
    return JSONResponse({"detail": detail}, status_code=422)
