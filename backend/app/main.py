import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.routes.analysis import router as analysis_router
from app.api.routes.auth import router as auth_router
from app.api.routes.competitors import router as competitors_router
from app.api.routes.finance import router as finance_router
from app.api.routes.products import router as products_router
from app.api.routes.reports import router as reports_router
from app.core.config import settings
from app.core.database import assert_runtime_config, init_db

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"


def _allowed_origins() -> list[str]:
    origins = [
        "http://127.0.0.1:8000",
        "http://localhost:8000",
    ]
    # Arayüz aynı kökten sunulur; bu adres, panodan API denendiğinde gerekir.
    public = os.environ.get("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
    if public.startswith("https://") and public not in origins:
        origins.append(public)
    return origins


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    assert_runtime_config()
    init_db()
    yield


app = FastAPI(title=settings.APP_NAME, lifespan=lifespan)

app.include_router(auth_router, prefix="/api/auth", tags=["Kimlik"])
app.include_router(products_router, prefix="/api/products", tags=["Ürünler"])
app.include_router(competitors_router, prefix="/api/products", tags=["Rakipler"])
app.include_router(finance_router, prefix="/api/finance", tags=["Kârlılık"])
app.include_router(analysis_router, prefix="/api/analysis", tags=["Analiz"])
app.include_router(reports_router, prefix="/api/reports", tags=["Raporlar"])

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "FiyatRadar AI"}


@app.middleware("http")
async def frontend_headers(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if not path.startswith("/api/"):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        # ETag ile yeniden doğrulanır; değişmeyen dosya 304 döner, güncelleme anında görünür.
        response.headers["Cache-Control"] = "no-cache"
    return response


# Arayüz aynı adresten sunulur; API yolları önce eşleştiği için /api/* etkilenmez.
if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
