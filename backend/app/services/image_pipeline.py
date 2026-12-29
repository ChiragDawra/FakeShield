"""FakeShield Backend — Image Forensics Pipeline.

Scores an image for signs of AI generation or manipulation using
explainable forensic checks that run on CPU with Pillow and NumPy:

1. Provenance metadata: AI-generator fingerprints (Stable Diffusion /
   ComfyUI parameters, IPTC "trainedAlgorithmicMedia", generator names
   in the Software tag), plus C2PA content credentials.
2. Camera metadata: EXIF make/model/exposure data from a real camera.
3. Editing metadata: editor names in the Software tag.
4. Error Level Analysis (JPEG only): measured and returned for manual
   review, but not scored (see _check_error_levels).
5. Fine detail: pixel-level detail and sensor noise relative to edge
   strength. Upscaled, smoothed and many synthetic images have less.
6. Dimensions: fixed sizes that image generators output.

The result is an *authenticity score* (1.0 = looks authentic,
0.0 = looks synthetic or manipulated) plus a plain-language reason for
every check that moved the score. These are heuristics, not a trained
classifier: missing metadata, for example, is common for images that were
re-uploaded to social media, so it only nudges the score.
"""

from __future__ import annotations

import asyncio
import io
import logging
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageChops, UnidentifiedImageError
from PIL.ExifTags import TAGS

logger = logging.getLogger(__name__)

PIPELINE_VERSION = "forensics-2"

# Largest side used for pixel analysis (keeps latency low on big photos).
_ANALYSIS_MAX_SIDE = 1024

# Refuse decompression bombs (about 50 megapixels).
Image.MAX_IMAGE_PIXELS = 50_000_000

# Text that image generators write into metadata.
_GENERATOR_MARKERS: tuple[tuple[bytes, str], ...] = (
    (b"compositeWithTrainedAlgorithmicMedia", "IPTC digital-source-type says the image contains AI-generated parts"),
    (b"trainedAlgorithmicMedia", "IPTC digital-source-type says the image was made by a trained AI model"),
    (b"Stable Diffusion", "Stable Diffusion is named in the metadata"),
    (b"Midjourney", "Midjourney is named in the metadata"),
    (b"DALL-E", "DALL-E is named in the metadata"),
    (b"DALL\xc2\xb7E", "DALL-E is named in the metadata"),
    (b"Adobe Firefly", "Adobe Firefly is named in the metadata"),
    (b"NovelAI", "NovelAI is named in the metadata"),
)

_C2PA_MARKER = b"c2pa"

# PNG text-chunk keys written by popular local generators.
_GENERATOR_PNG_KEYS = {
    "parameters": "Automatic1111 / Forge generation parameters are embedded",
    "prompt": "a ComfyUI prompt graph is embedded",
    "workflow": "a ComfyUI workflow is embedded",
    "sd-metadata": "InvokeAI generation metadata is embedded",
    "invokeai_metadata": "InvokeAI generation metadata is embedded",
    "dream": "InvokeAI generation metadata is embedded",
}

_EDITOR_NAMES = ("photoshop", "gimp", "lightroom", "affinity", "pixelmator", "snapseed", "picsart", "facetune")

# Output sizes that image generators commonly produce.
_GENERATOR_SIZES = {
    (512, 512), (768, 768), (1024, 1024), (2048, 2048),
    (1024, 1792), (1792, 1024), (1344, 768), (768, 1344),
    (1216, 832), (832, 1216), (1152, 896), (896, 1152),
    (1536, 1024), (1024, 1536), (1536, 640), (640, 1536),
}


@dataclass
class ForensicReport:
    """Everything one image analysis found."""

    score: float = 0.6  # neutral prior: "no clear signs either way"
    reasons: list[str] = field(default_factory=list)
    signals: dict = field(default_factory=dict)

    def adjust(self, delta: float, reason: str) -> None:
        self.score += delta
        self.reasons.append(reason)


class InvalidImageError(ValueError):
    """Raised when the bytes cannot be decoded as an image."""


async def analyze_image(image_bytes: bytes) -> dict:
    """Run the forensic checks without blocking the event loop.

    Returns:
        dict with keys: confidence (authenticity score, 0–1),
        reasons (list[str]) and signals (dict of raw measurements).
    """
    loop = asyncio.get_running_loop()
    report = await loop.run_in_executor(None, run_forensics, image_bytes)
    return {
        "confidence": report.score,
        "reasons": report.reasons,
        "signals": report.signals,
    }


def run_forensics(image_bytes: bytes) -> ForensicReport:
    """Synchronous forensic analysis of raw image bytes."""
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img.load()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as e:
        raise InvalidImageError(f"Could not decode image: {e}") from e

    report = ForensicReport()
    report.signals.update(
        {
            "pipeline": PIPELINE_VERSION,
            "format": img.format,
            "width": img.width,
            "height": img.height,
            "bytes": len(image_bytes),
        }
    )

    generator_found = _check_generator_metadata(img, image_bytes, report)
    if not generator_found:
        camera_found = _check_camera_metadata(img, report)
        _check_editing_software(img, report)
        _check_dimensions(img, camera_found, report)
        rgb = _prepare_rgb(img)
        if img.format == "JPEG":
            _check_error_levels(rgb, report)
        _check_detail(rgb, report)

    if not report.reasons:
        report.reasons.append(
            "No forensic check found anything unusual, but no red flags is not proof that the image is authentic."
        )

    report.score = round(max(0.02, min(0.98, report.score)), 4)
    return report


# ── Metadata checks ───────────────────────────────────────────────────

def _check_generator_metadata(img: Image.Image, raw: bytes, report: ForensicReport) -> bool:
    found: list[str] = []

    for key, meaning in _GENERATOR_PNG_KEYS.items():
        if key in img.info and meaning not in found:
            found.append(meaning)

    head = raw[:262144]  # metadata lives near the start of the file
    haystack = head + _software_tag(img).encode("utf-8", "ignore")
    for marker, meaning in _GENERATOR_MARKERS:
        if marker in haystack and meaning not in found:
            # The composite marker contains the plain one; report only once.
            if marker == b"trainedAlgorithmicMedia" and any("AI-generated parts" in m for m in found):
                continue
            found.append(meaning)

    has_c2pa = _C2PA_MARKER in head
    report.signals["generator_metadata"] = found
    report.signals["c2pa"] = has_c2pa

    if found:
        report.score = 0.05
        report.reasons.append(f"AI-generator fingerprint in the metadata: {found[0]}.")
        for extra in found[1:3]:
            report.reasons.append(f"Also found: {extra}.")
        return True
    if has_c2pa:
        # C2PA proves provenance data exists, not who made the image.
        report.reasons.append(
            "Content credentials (C2PA) are embedded. A C2PA viewer such as contentcredentials.org/verify shows which tool made the image."
        )
    return False


def _exif(img: Image.Image) -> dict:
    try:
        raw = img.getexif()
    except Exception:  # corrupt EXIF should never fail the request
        return {}
    out = {TAGS.get(k, k): v for k, v in raw.items()}
    try:
        out.update({TAGS.get(k, k): v for k, v in raw.get_ifd(0x8769).items()})
    except Exception:
        pass
    return out


def _software_tag(img: Image.Image) -> str:
    sw = _exif(img).get("Software") or img.info.get("Software") or img.info.get("software") or ""
    return str(sw)


def _check_camera_metadata(img: Image.Image, report: ForensicReport) -> bool:
    exif = _exif(img)
    make = str(exif.get("Make", "")).strip("\x00 ")
    model = str(exif.get("Model", "")).strip("\x00 ")
    exposure_fields = [
        f for f in ("ExposureTime", "FNumber", "ISOSpeedRatings", "FocalLength", "DateTimeOriginal") if f in exif
    ]

    camera = f"{make} {model}".strip()
    report.signals["exif_fields"] = len(exif)
    report.signals["camera"] = camera or None

    if camera:
        if len(exposure_fields) >= 2:
            report.adjust(0.15, f"Camera metadata present ({camera}, with exposure settings).")
        else:
            report.adjust(0.08, f"Camera metadata present ({camera}).")
        return True
    if not exif:
        report.adjust(-0.05, "No EXIF metadata. This is common after social-media re-uploads, so on its own it proves little.")
    return False


def _check_editing_software(img: Image.Image, report: ForensicReport) -> None:
    software = _software_tag(img).lower()
    editor = next((name for name in _EDITOR_NAMES if name in software), None)
    report.signals["editor"] = editor
    if editor:
        report.adjust(-0.1, f"The image was saved by an editing app ({editor.title()}), so it may have been altered.")


def _check_dimensions(img: Image.Image, camera_found: bool, report: ForensicReport) -> None:
    size = (img.width, img.height)
    report.signals["generator_size"] = size in _GENERATOR_SIZES
    if size in _GENERATOR_SIZES and not camera_found:
        report.adjust(-0.05, f"{img.width}×{img.height} is a standard output size for image generators.")


# ── Pixel checks ──────────────────────────────────────────────────────

def _prepare_rgb(img: Image.Image) -> Image.Image:
    rgb = img.convert("RGB")
    longest = max(rgb.size)
    if longest > _ANALYSIS_MAX_SIDE:
        scale = _ANALYSIS_MAX_SIDE / longest
        rgb = rgb.resize((max(1, int(rgb.width * scale)), max(1, int(rgb.height * scale))), Image.LANCZOS)
    return rgb


def error_level_stats(rgb: Image.Image, quality: int = 90, block: int = 16) -> dict:
    """Error Level Analysis: re-save as JPEG and measure how unevenly it changes.

    Returns the mean error, the spread of per-block errors relative to the
    mean (coefficient of variation), and the share of "hot" blocks whose
    error is far above the average. A small cluster of hot blocks means some
    regions re-compress very differently from the rest.
    """
    buf = io.BytesIO()
    rgb.save(buf, "JPEG", quality=quality)
    resaved = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
    diff = np.asarray(ImageChops.difference(rgb, resaved), dtype=np.float32).mean(axis=2)

    h, w = diff.shape
    hb, wb = h // block, w // block
    if hb < 2 or wb < 2:
        return {"mean": round(float(diff.mean()), 4), "block_cv": 0.0, "hot_block_ratio": 0.0}
    blocks = diff[: hb * block, : wb * block].reshape(hb, block, wb, block).mean(axis=(1, 3))
    mean = float(blocks.mean())
    cv = float(blocks.std() / mean) if mean > 1e-6 else 0.0
    hot = float((blocks > max(3 * mean, 2.0)).mean())
    return {"mean": round(float(diff.mean()), 4), "block_cv": round(cv, 4), "hot_block_ratio": round(hot, 4)}


def _check_error_levels(rgb: Image.Image, report: ForensicReport) -> None:
    """Record ELA measurements without scoring them.

    On test photos with pasted-in patches, these global ELA numbers did not
    separate edited from untouched images reliably (texture-rich regions
    light up too, and the result depends on the original JPEG quality).
    They are returned in `signals` for manual review only.
    """
    report.signals["ela"] = error_level_stats(rgb, quality=75)


def detail_stats(rgb: Image.Image) -> dict:
    """Fine-detail ratio: pixel-level detail relative to edge strength.

    Measured as the mean absolute Laplacian (pixel-to-pixel detail and
    sensor noise) divided by the mean absolute gradient (edges). Untouched
    sample photos measured 0.94–1.35; the same photos upscaled 2–8× measured
    0.39–0.85, because interpolation removes pixel-level detail while
    keeping the edges.
    """
    gray = np.asarray(rgb.convert("L"), dtype=np.float32)
    n = min(gray.shape[0], gray.shape[1], 512)
    if n < 32:
        return {"detail_ratio": None}
    cy, cx = gray.shape[0] // 2, gray.shape[1] // 2
    c = gray[cy - n // 2 : cy - n // 2 + n, cx - n // 2 : cx - n // 2 + n]
    lap = 4 * c[1:-1, 1:-1] - c[:-2, 1:-1] - c[2:, 1:-1] - c[1:-1, :-2] - c[1:-1, 2:]
    grad = float(np.abs(np.diff(c, axis=1)).mean() + np.abs(np.diff(c, axis=0)).mean())
    if grad < 1.0:  # flat image: nothing to measure
        return {"detail_ratio": None}
    return {"detail_ratio": round(float(np.abs(lap).mean()) / grad, 4)}


DETAIL_THRESHOLD = 0.88


def _check_detail(rgb: Image.Image, report: ForensicReport) -> None:
    stats = detail_stats(rgb)
    report.signals["detail"] = stats
    ratio = stats["detail_ratio"]
    if ratio is not None and ratio < DETAIL_THRESHOLD:
        report.adjust(
            -0.07,
            "Unusually little pixel-level detail or sensor noise for its sharpness, which is typical of upscaled, smoothed or synthetic images.",
        )
