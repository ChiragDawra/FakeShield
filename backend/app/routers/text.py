"""FakeShield Backend — Text Verification Router."""

import time
import logging

from fastapi import APIRouter

from app.models.schemas import TextVerifyRequest, VerificationResponse
from app.services.cache import get_cached, set_cached
from app.services.text_pipeline import analyze_text
from app.utils.hashing import compute_md5_str

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post(
    "/text",
    response_model=VerificationResponse,
    summary="Verify text for misinformation indicators",
)
async def verify_text(req: TextVerifyRequest):
    """Accepts a text payload for fact-checking.

    Pipeline:
    1. Compute MD5 hash of text.
    2. Check Redis cache — return instantly on HIT.
    3. On MISS: run NER + fact-check pipeline via asyncio.gather(),
       cache result, return.
    """
    start = time.perf_counter()

    # ── Compute hash & check cache ────────────────────────────────
    content_hash = compute_md5_str(req.text)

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

    # ── Run NER + fact-check pipeline ─────────────────────────────
    result = await analyze_text(req.text)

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
