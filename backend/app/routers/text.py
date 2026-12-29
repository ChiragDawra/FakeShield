"""FakeShield Backend — Text Verification Router."""

import logging
import time

from fastapi import APIRouter

from app.models.schemas import TextVerifyRequest, VerificationResponse, verdict_for
from app.services.cache import get_cached, set_cached
from app.services.text_pipeline import PIPELINE_VERSION, analyze_text
from app.utils.hashing import compute_md5_str

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post(
    "/text",
    response_model=VerificationResponse,
    summary="Verify text for misinformation indicators",
)
async def verify_text(req: TextVerifyRequest):
    """Accepts a text payload for credibility checking.

    Pipeline:
    1. Normalise whitespace and compute MD5 (cache key).
    2. Check Redis cache — return instantly on HIT.
    3. On MISS: run known-claim, fact-check and style checks, cache, return.
    """
    start = time.perf_counter()
    text = " ".join(req.text.split())
    content_hash = compute_md5_str(text)
    cache_key = f"{PIPELINE_VERSION}:{content_hash}"

    cached = await get_cached(cache_key)
    if cached:
        elapsed = (time.perf_counter() - start) * 1000
        return VerificationResponse(
            **cached, cached=True, processing_time_ms=round(elapsed, 2), content_hash=content_hash
        )

    result = await analyze_text(text)
    response_data = {
        "verdict": verdict_for(result["confidence"]),
        "confidence": result["confidence"],
        "reasons": result["reasons"],
        "signals": {**result["signals"], "claims_checked": result["claims_checked"]},
    }
    await set_cached(cache_key, response_data)

    elapsed = (time.perf_counter() - start) * 1000
    return VerificationResponse(
        **response_data, cached=False, processing_time_ms=round(elapsed, 2), content_hash=content_hash
    )
