from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.catalog.router import router as catalog_router

app = FastAPI(title="TrendFit")
app.include_router(catalog_router, prefix="/api")
# 직접 그린 가상 상품 그림. 출처는 catalog/images/README.md
app.mount(
    "/api/product-images",
    StaticFiles(directory=Path(__file__).parent / "catalog" / "images"),
)
