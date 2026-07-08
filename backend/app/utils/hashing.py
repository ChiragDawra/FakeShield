"""FakeShield Backend — Hashing Utilities (MD5 + Perceptual Hash)."""

import hashlib
import io
from PIL import Image
import imagehash


def compute_md5(data: bytes) -> str:
    """Compute MD5 hex digest of raw bytes."""
    return hashlib.md5(data).hexdigest()


def compute_md5_str(text: str) -> str:
    """Compute MD5 hex digest of a string."""
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def compute_phash(image_bytes: bytes) -> str:
    """Compute perceptual hash of an image using imagehash library.

    Perceptual hashes are resilient to minor resizing, compression,
    and color adjustments — ideal for matching viral content variants.
    """
    img = Image.open(io.BytesIO(image_bytes))
    phash = imagehash.phash(img)
    return str(phash)
