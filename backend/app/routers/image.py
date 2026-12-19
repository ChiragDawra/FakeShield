"""FakeShield Backend — Image Verification Router."""

import base64
import binascii
import logging
import time

from fastapi import APIRouter, HTTPException

from app.config import get_settings
from app.models.schemas import ImageVerifyRequest, VerificationResponse, verdict_for
from app.services.cache import get_cached, set_cached
from app.services.image_pipeline import PIPELINE_VERSION, InvalidImageError, analyze_image
from app.utils.hashing import compute_md5, compute_phash
from app.utils.safe_fetch import FetchError, fetch_image

logger = logging.getLogger(__name__)
router = APIRouter()


def decode_base64_image(data: str, max_bytes: int) -> bytes:
    """Decode base64 image data, accepting an optional data: URL prefix."""
    if data.startswith("data:"):
        header, _, data = data.partition(",")
        if ";base64" not in header:
            raise HTTPException(400, "Only base64 data URLs are supported.")
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(400, "Invalid base64 image data.")
    if len(raw) > max_bytes:
        raise HTTPException(413, "The image is too large to analyse.")
    return raw


@router.post(
    "/image",
    response_model=VerificationResponse,
    summary="Verify an image for signs of AI generation or manipulation",
)
async def verify_image(req: ImageVerifyRequest):
    """Accepts an image URL or base64-encoded image.

    Pipeline:
    1. Fetch image bytes (safe download from URL, or decode base64).
    2. Compute perceptual hash + MD5 (cache key).
    3. Check Redis cache — return instantly on HIT.
    4. On MISS: run the forensic pipeline, cache the result, return.
    """
    settings = get_settings()
    start = time.perf_counter()

    if req.image_base64:
        image_bytes = decode_base64_image(req.image_base64, settings.max_image_bytes)
    elif req.image_url:
        if req.image_url.startswith("data:"):
            image_bytes = decode_base64_image(req.image_url, settings.max_image_bytes)
        else:
            try:
                image_bytes = await fetch_image(
                    req.image_url, settings.max_image_bytes, settings.image_fetch_timeout_seconds
                )
            except FetchError as e:
                raise HTTPException(e.status_code, str(e))
    else:
        raise HTTPException(400, "Provide either image_url or image_base64.")

    # Metadata checks differ between files that look the same, so the key
    # combines the perceptual hash with the exact-bytes hash.
    try:
        content_hash = f"{compute_phash(image_bytes)}-{compute_md5(image_bytes)[:12]}"
    except Exception:
        raise HTTPException(400, "The data is not a readable image.")

    cache_key = f"{PIPELINE_VERSION}:{content_hash}"
    cached = await get_cached(cache_key)
    if cached:
        elapsed = (time.perf_counter() - start) * 1000
        return VerificationResponse(
            **cached, cached=True, processing_time_ms=round(elapsed, 2), content_hash=content_hash
        )

    try:
        result = await analyze_image(image_bytes)
    except InvalidImageError as e:
        raise HTTPException(400, str(e))

    response_data = {
        "verdict": verdict_for(result["confidence"]),
        "confidence": result["confidence"],
        "reasons": result["reasons"],
        "signals": result["signals"],
    }
    await set_cached(cache_key, response_data)

    elapsed = (time.perf_counter() - start) * 1000
    return VerificationResponse(
        **response_data, cached=False, processing_time_ms=round(elapsed, 2), content_hash=content_hash
    )
