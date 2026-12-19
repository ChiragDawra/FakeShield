import asyncio

import numpy as np
import pytest
from PIL import Image, PngImagePlugin

from app.models.schemas import verdict_for
from app.services.image_pipeline import InvalidImageError, analyze_image, run_forensics
from conftest import encode


def camera_exif():
    exif = Image.Exif()
    exif[271] = "Canon"
    exif[272] = "EOS 80D"
    ifd = exif.get_ifd(0x8769)
    ifd[33434] = (1, 200)  # ExposureTime
    ifd[33437] = (28, 10)  # FNumber
    return exif


def test_stable_diffusion_png_is_flagged_fake(photo):
    info = PngImagePlugin.PngInfo()
    info.add_text("parameters", "a cat in space, Steps: 30, Sampler: Euler a, CFG scale: 7")
    report = run_forensics(encode(photo, "PNG", pnginfo=info))
    assert report.score < 0.1
    assert verdict_for(report.score) == "fake"
    assert "Automatic1111" in report.reasons[0]


def test_comfyui_workflow_is_flagged(photo):
    info = PngImagePlugin.PngInfo()
    info.add_text("workflow", '{"nodes": []}')
    assert verdict_for(run_forensics(encode(photo, "PNG", pnginfo=info)).score) == "fake"


def test_iptc_ai_source_type_in_xmp_is_flagged(photo):
    raw = encode(photo, "JPEG", quality=90)
    xmp = b'<x:xmpmeta><Iptc4xmpExt:DigitalSourceType>http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia</Iptc4xmpExt:DigitalSourceType></x:xmpmeta>'
    # insert an APP1 segment right after the SOI marker
    segment = b"\xff\xe1" + (len(xmp) + 2).to_bytes(2, "big") + xmp
    report = run_forensics(raw[:2] + segment + raw[2:])
    assert report.score < 0.1
    assert "trained AI model" in report.reasons[0]


def test_generator_name_in_software_tag(photo):
    exif = Image.Exif()
    exif[305] = "Adobe Firefly"
    assert verdict_for(run_forensics(encode(photo, "JPEG", exif=exif)).score) == "fake"


def test_camera_photo_scores_real(photo):
    report = run_forensics(encode(photo, "JPEG", quality=92, exif=camera_exif()))
    assert verdict_for(report.score) == "real"
    assert report.signals["camera"] == "Canon EOS 80D"
    assert any("Camera metadata" in r for r in report.reasons)


def test_plain_photo_without_metadata_is_inconclusive(photo):
    report = run_forensics(encode(photo, "JPEG", quality=90))
    assert verdict_for(report.score) == "inconclusive"
    assert any("No EXIF" in r for r in report.reasons)
    assert "ela" in report.signals


def test_editing_software_lowers_score(photo):
    plain = run_forensics(encode(photo, "JPEG", exif=camera_exif()))
    exif = camera_exif()
    exif[305] = "Adobe Photoshop 25.0 (Windows)"
    edited = run_forensics(encode(photo, "JPEG", exif=exif))
    assert edited.score < plain.score
    assert edited.signals["editor"] == "photoshop"


def test_upscaled_smooth_image_loses_points(photo):
    smooth = photo.resize((160, 120), Image.BILINEAR).resize(photo.size, Image.BILINEAR)
    sharp = run_forensics(encode(photo, "JPEG", quality=90))
    soft = run_forensics(encode(smooth, "JPEG", quality=90))
    assert soft.signals["detail"]["detail_ratio"] < 0.88 < sharp.signals["detail"]["detail_ratio"]
    assert soft.score < sharp.score


def test_generator_size_without_camera_is_noted():
    img = Image.fromarray((np.random.default_rng(3).random((1024, 1024, 3)) * 255).astype("uint8"))
    report = run_forensics(encode(img, "JPEG", quality=90))
    assert report.signals["generator_size"] is True
    assert any("1024×1024" in r for r in report.reasons)


def test_same_image_always_gets_same_score(photo):
    raw = encode(photo, "JPEG", quality=88)
    assert run_forensics(raw).score == run_forensics(raw).score


def test_garbage_bytes_raise():
    with pytest.raises(InvalidImageError):
        run_forensics(b"definitely not an image")


def test_async_wrapper_returns_api_shape(photo):
    result = asyncio.run(analyze_image(encode(photo)))
    assert set(result) == {"confidence", "reasons", "signals"}
    assert 0 <= result["confidence"] <= 1
