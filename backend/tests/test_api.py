import base64

import pytest
from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin

from app.main import app
from conftest import encode


@pytest.fixture(scope="module")
def client():
    # Redis is not running in tests: the API must still work, uncached.
    with TestClient(app) as c:
        yield c


def test_health_reports_degraded_without_redis(client):
    body = client.get("/health").json()
    assert body["status"] == "degraded"
    assert body["redis_connected"] is False
    assert body["version"] == "2.0.0"


def test_verify_text(client):
    r = client.post("/v1/verify/text", json={"text": "Breaking: the moon landing was faked, scientists baffled!!!"})
    assert r.status_code == 200
    body = r.json()
    assert body["verdict"] == "fake"
    assert body["cached"] is False
    assert body["signals"]["known_claims"] == 1


def test_verify_text_too_short(client):
    assert client.post("/v1/verify/text", json={"text": "short"}).status_code == 422


def test_verify_image_base64(client, photo):
    info = PngImagePlugin.PngInfo()
    info.add_text("parameters", "Steps: 20, Sampler: DPM++ 2M")
    payload = base64.b64encode(encode(photo, "PNG", pnginfo=info)).decode()
    r = client.post("/v1/verify/image", json={"image_base64": payload})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["verdict"] == "fake"
    assert body["signals"]["format"] == "PNG"


def test_verify_image_data_url(client, photo):
    data_url = "data:image/jpeg;base64," + base64.b64encode(encode(photo)).decode()
    r = client.post("/v1/verify/image", json={"image_url": data_url})
    assert r.status_code == 200
    assert r.json()["verdict"] in ("inconclusive", "suspicious", "real")


def test_verify_image_rejects_bad_base64(client):
    assert client.post("/v1/verify/image", json={"image_base64": "%%%not-base64%%%"}).status_code == 400


def test_verify_image_rejects_non_image(client):
    payload = base64.b64encode(b"hello world, not an image").decode()
    assert client.post("/v1/verify/image", json={"image_base64": payload}).status_code == 400


def test_verify_image_blocks_private_url(client):
    r = client.post("/v1/verify/image", json={"image_url": "http://127.0.0.1:6379/"})
    assert r.status_code == 400
    assert "private" in r.json()["detail"]


def test_verify_image_needs_input(client):
    assert client.post("/v1/verify/image", json={}).status_code == 400


def test_cors_allows_extension_origin_only(client):
    ok = client.options(
        "/v1/verify/text",
        headers={"Origin": "chrome-extension://abcdefghijklmnopabcdefghijklmnop", "Access-Control-Request-Method": "POST"},
    )
    assert ok.headers.get("access-control-allow-origin") == "chrome-extension://abcdefghijklmnopabcdefghijklmnop"
    bad = client.options(
        "/v1/verify/text",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in bad.headers
