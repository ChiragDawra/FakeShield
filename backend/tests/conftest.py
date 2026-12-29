import io
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _photo_like(width=640, height=480, seed=1) -> Image.Image:
    """Textured test image with photo-like fine detail (no metadata)."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:height, 0:width]
    base = 120 + 60 * np.sin(x / 37.0) * np.cos(y / 53.0)
    noise = rng.normal(0, 18, size=(height, width))
    gray = np.clip(base + noise, 0, 255)
    rgb = np.stack([gray, np.clip(gray * 0.9 + 10, 0, 255), np.clip(gray * 0.8 + 25, 0, 255)], axis=2)
    return Image.fromarray(rgb.astype("uint8"))


@pytest.fixture
def photo():
    return _photo_like()


def encode(img: Image.Image, fmt: str = "JPEG", **kwargs) -> bytes:
    buf = io.BytesIO()
    img.save(buf, fmt, **kwargs)
    return buf.getvalue()
