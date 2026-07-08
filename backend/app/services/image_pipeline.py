"""FakeShield Backend — Image Analysis Pipeline (Mock ONNX Inference).

This module simulates a quantized EfficientNet/ViT model running via
ONNX Runtime. In production, replace the mock logic with actual model
loading and inference.
"""

import asyncio
import hashlib
import logging
import random

logger = logging.getLogger(__name__)


async def analyze_image(image_bytes: bytes) -> dict:
    """Run mock deepfake detection on raw image bytes.

    Simulates ONNX Runtime inference with realistic latency
    and returns structured analysis results.

    Returns:
        dict with keys: confidence (float), reasons (list[str]), artifacts (dict)
    """
    # Simulate model inference latency (50–200ms for quantized model)
    await asyncio.sleep(random.uniform(0.05, 0.2))

    # Deterministic-ish score based on image content hash
    content_sig = hashlib.sha256(image_bytes[:4096]).hexdigest()
    seed = int(content_sig[:8], 16)
    rng = random.Random(seed)

    confidence = round(rng.uniform(0.15, 0.95), 4)

    # Generate artifact analysis reasons based on score
    reasons = _generate_image_reasons(confidence, rng)

    artifacts = {
        "model": "EfficientNet-B0-Quantized (ONNX)",
        "input_size": len(image_bytes),
        "frequency_analysis": rng.choice(["normal", "anomalous", "inconclusive"]),
        "face_detected": rng.choice([True, False]),
        "compression_artifacts": rng.choice(["none", "minor", "significant"]),
    }

    logger.info(
        "Image analysis complete: confidence=%.4f, artifacts=%s",
        confidence, artifacts.get("frequency_analysis"),
    )

    return {
        "confidence": confidence,
        "reasons": reasons,
        "artifacts": artifacts,
    }


def _generate_image_reasons(confidence: float, rng: random.Random) -> list[str]:
    """Generate human-readable analysis reasons based on confidence level."""
    if confidence >= 0.75:
        pool = [
            "No frequency-domain anomalies detected in DCT analysis.",
            "Facial landmark consistency within normal parameters.",
            "EXIF metadata present and internally consistent.",
            "Compression artifacts match expected JPEG encoding patterns.",
            "No evidence of GAN-typical checkerboard artifacts.",
            "Color channel histograms show natural distribution.",
        ]
    elif confidence >= 0.4:
        pool = [
            "Minor frequency-domain irregularities detected.",
            "Slight inconsistencies in facial boundary regions.",
            "EXIF metadata partially stripped — possible re-encoding.",
            "Localized compression mismatch near facial features.",
            "Edge sharpness variance exceeds typical thresholds.",
            "Subtle color banding in gradient regions.",
        ]
    else:
        pool = [
            "Significant frequency-domain anomalies consistent with GAN synthesis.",
            "Facial landmark positions show unnatural symmetry patterns.",
            "Complete absence of EXIF metadata — likely synthetic origin.",
            "Checkerboard artifacts detected in upsampled regions.",
            "Inconsistent lighting direction across facial planes.",
            "Texture repetition patterns indicative of neural generation.",
        ]

    return rng.sample(pool, k=min(3, len(pool)))
