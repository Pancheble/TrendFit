from fastapi import FastAPI

from app.catalog.router import router as catalog_router

app = FastAPI(title="TrendFit")
app.include_router(catalog_router, prefix="/api")
