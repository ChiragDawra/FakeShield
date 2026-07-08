"""FakeShield Backend — Image Verification Router."""

import time
import logging

import httpx
from fastapi import APIRouter, HTTPException

from app.models.schemas import ImageVerifyRequest, VerificationResponse
from app.services.cache import get_cached, set_cached
from app.services.image_pipeline import analyze_image
from app.utils.hashing import compute_phash

import base64

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post(
    "/image",
    response_model=VerificationResponse,
    summary="Verify an image for deepfake indicators",
)
async def verify_image(req: ImageVerifyRequest):
    """Accepts an image URL or base64-encoded image.

    Pipeline:
    1. Fetch image bytes (from URL or decode base64).
    2. Compute perceptual hash.
    3. Check Redis cache — return instantly on HIT.
    4. On MISS: run ONNX inference pipeline, cache result, return.
    """
    start = time.perf_counter()

    # ── Get image bytes ───────────────────────────────────────────
    if req.image_url:
        image_bytes = await _fetch_image(req.image_url)
    elif req.image_base64:
        try:
            image_bytes = base64.b64decode(req.image_base64)
        except Exception:
            raise HTTPException(400, "Invalid base64 image data.")
    else:
        raise HTTPException(400, "Provide either image_url or image_base64.")

    # ── Compute hash & check cache ────────────────────────────────
    try:
        content_hash = compute_phash(image_bytes)
    except Exception as e:
        logger.warning("pHash failed, falling back to MD5: %s", e)
        from app.utils.hashing import compute_md5
        content_hash = compute_md5(image_bytes)

    cached = await get_cached(content_hash)
    if cached:
        elapsed = (time.perf_counter() - start) * 1000
        return VerificationResponse(
            verdict=cached["verdict"],
            confidence=cached["confidence"],
            reasons=cached["reasons"],
            cached=True,
            processing_time_ms=round(elapsed, 2),
            content_hash=content_hash,
        )

    # ── Run ML pipeline ───────────────────────────────────────────
    result = await analyze_image(image_bytes)

    confidence = result["confidence"]
    if confidence >= 0.75:
        verdict = "real"
    elif confidence >= 0.4:
        verdict = "suspicious"
    else:
        verdict = "fake"

    elapsed = (time.perf_counter() - start) * 1000

    response_data = {
        "verdict": verdict,
        "confidence": confidence,
        "reasons": result["reasons"],
    }

    # ── Cache result ──────────────────────────────────────────────
    await set_cached(content_hash, response_data)

    return VerificationResponse(
        **response_data,
        cached=False,
        processing_time_ms=round(elapsed, 2),
        content_hash=content_hash,
    )


async def _fetch_image(url: str) -> bytes:
    """Download image from URL with timeout."""
    try:
        async with httpx.AsyncClient(timeout=5.0, follow_redirects=True) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            content_type = resp.headers.get("content-type", "")
            if not content_type.startswith("image/"):
                raise HTTPException(400, f"URL did not return an image: {content_type}")
            return resp.content
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Failed to fetch image: {e}")
