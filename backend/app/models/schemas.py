"""FakeShield Backend — Pydantic Request/Response Schemas."""

from typing import Optional

from pydantic import BaseModel, Field

# ── Requests ──────────────────────────────────────────────────────────


class ImageVerifyRequest(BaseModel):
    """Request payload for image verification."""

    image_url: Optional[str] = Field(
        None, max_length=15_000_000, description="Public URL of the image to verify (or a base64 data: URL)."
    )
    image_base64: Optional[str] = Field(
        None,
        max_length=15_000_000,
        description="Base64-encoded image data (a data: URL prefix is accepted).",
    )


class TextVerifyRequest(BaseModel):
    """Request payload for text verification."""

    text: str = Field(..., min_length=10, max_length=10000, description="Text content to verify.")


# ── Responses ─────────────────────────────────────────────────────────


class VerificationResponse(BaseModel):
    """Unified response for both image and text verification."""

    verdict: str = Field(..., description="Classification: real, inconclusive, suspicious, or fake.")
    confidence: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Authenticity/credibility score 0.0–1.0 (higher = more likely genuine).",
    )
    reasons: list[str] = Field(default_factory=list, description="Plain-language reasons for the score.")
    signals: dict = Field(default_factory=dict, description="Raw measurements behind the score.")
    cached: bool = Field(False, description="Whether result was served from cache.")
    processing_time_ms: float = Field(..., description="Total processing time in milliseconds.")
    content_hash: str = Field("", description="Hash of the analyzed content.")


class HealthResponse(BaseModel):
    """Health check response."""

    status: str = "ok"
    version: str = ""
    redis_connected: bool = False
    factcheck_enabled: bool = False
    spacy_loaded: bool = False


def verdict_for(score: float) -> str:
    """Map a 0–1 authenticity score to a verdict label."""
    if score >= 0.7:
        return "real"
    if score >= 0.5:
        return "inconclusive"
    if score >= 0.3:
        return "suspicious"
    return "fake"
