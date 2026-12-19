"""FakeShield Backend — FastAPI Application Entry Point."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.models.schemas import HealthResponse
from app.services.cache import init_redis, close_redis, is_redis_healthy
from app.services import text_pipeline
from app.services.text_pipeline import load_spacy_model
from app.routers import image, text

# ── Logging ───────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


# ── Lifespan (startup/shutdown) ───────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifecycle: Redis pool + spaCy model."""
    settings = get_settings()
    logger.info("Starting %s v%s", settings.app_name, settings.app_version)

    # Startup
    try:
        await init_redis()
    except Exception as e:
        logger.warning("Redis unavailable at startup: %s (caching disabled)", e)

    load_spacy_model(settings.spacy_model)

    yield

    # Shutdown
    await close_redis()
    logger.info("Shutdown complete.")


# ── App Factory ───────────────────────────────────────────────────────
settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Explainable deepfake & misinformation detection API.",
    lifespan=lifespan,
)

# ── CORS ──────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=settings.cors_origin_regex,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

# ── Routers ───────────────────────────────────────────────────────────
app.include_router(image.router, prefix="/v1/verify", tags=["Image Verification"])
app.include_router(text.router, prefix="/v1/verify", tags=["Text Verification"])


# ── Health Check ──────────────────────────────────────────────────────
@app.get("/health", response_model=HealthResponse, tags=["System"])
async def health_check():
    """Health check endpoint for monitoring and extension status."""
    redis_ok = await is_redis_healthy()
    return HealthResponse(
        status="ok" if redis_ok else "degraded",
        version=settings.app_version,
        redis_connected=redis_ok,
        factcheck_enabled=bool(settings.factcheck_api_key),
        spacy_loaded=text_pipeline._nlp is not None,
    )
