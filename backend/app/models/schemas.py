"""FakeShield Backend — Pydantic Request/Response Schemas."""

from pydantic import BaseModel, Field
from typing import Optional


# ── Requests ──────────────────────────────────────────────────────────

class ImageVerifyRequest(BaseModel):
    """Request payload for image verification."""
    image_url: Optional[str] = Field(None, description="Public URL of the image to verify.")
    image_base64: Optional[str] = Field(None, description="Base64-encoded image data.")


class TextVerifyRequest(BaseModel):
    """Request payload for text verification."""
    text: str = Field(..., min_length=10, max_length=10000, description="Text content to verify.")


# ── Responses ─────────────────────────────────────────────────────────

class VerificationResponse(BaseModel):
    """Unified response for both image and text verification."""
    verdict: str = Field(..., description="Classification: real, suspicious, or fake.")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Confidence score 0.0–1.0.")
    reasons: list[str] = Field(default_factory=list, description="AI-generated analysis reasons.")
    cached: bool = Field(False, description="Whether result was served from cache.")
    processing_time_ms: float = Field(..., description="Total processing time in milliseconds.")
    content_hash: str = Field("", description="Hash of the analyzed content.")


class HealthResponse(BaseModel):
    """Health check response."""
    status: str = "ok"
    version: str = ""
    redis_connected: bool = False
