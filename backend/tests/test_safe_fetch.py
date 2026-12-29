import asyncio

import httpx
import pytest

from app.utils.safe_fetch import FetchError, fetch_image, is_public_ip, validate_url

PUBLIC = lambda host: ["93.184.216.34"]  # noqa: E731


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "172.16.0.1", "169.254.169.254", "::1", "fd00::1", "0.0.0.0", "::ffff:127.0.0.1"])
def test_private_addresses_rejected(ip):
    assert not is_public_ip(ip)


def test_public_address_allowed():
    assert is_public_ip("8.8.8.8")


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com/a.jpg", "gopher://x", "http:///nohost"])
def test_bad_schemes_rejected(url):
    with pytest.raises(FetchError):
        asyncio.run(validate_url(url, PUBLIC))


def test_metadata_endpoint_rejected():
    with pytest.raises(FetchError, match="private"):
        asyncio.run(validate_url("http://metadata.internal/latest", lambda h: ["169.254.169.254"]))


def _run_fetch(handler, url="https://img.example/cat.jpg", max_bytes=1000, resolver=PUBLIC):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False) as c:
            return await fetch_image(url, max_bytes, client=c, resolver=resolver)

    return asyncio.run(go())


def test_fetch_ok():
    data = _run_fetch(lambda r: httpx.Response(200, headers={"content-type": "image/jpeg"}, content=b"abc"))
    assert data == b"abc"


def test_fetch_rejects_non_image():
    with pytest.raises(FetchError, match="did not return an image"):
        _run_fetch(lambda r: httpx.Response(200, headers={"content-type": "text/html"}, content=b"<html>"))


def test_fetch_enforces_size_cap():
    with pytest.raises(FetchError, match="too large"):
        _run_fetch(lambda r: httpx.Response(200, headers={"content-type": "image/png"}, content=b"x" * 5000))


def test_redirect_to_private_address_is_blocked():
    def handler(request):
        if request.url.host == "img.example":
            return httpx.Response(302, headers={"location": "http://internal.service/secret.png"})
        return httpx.Response(200, headers={"content-type": "image/png"}, content=b"secret")

    resolver = lambda host: ["10.1.2.3"] if host == "internal.service" else ["93.184.216.34"]  # noqa: E731
    with pytest.raises(FetchError, match="private"):
        _run_fetch(handler, resolver=resolver)


def test_redirect_loop_stops():
    with pytest.raises(FetchError, match="too many"):
        _run_fetch(lambda r: httpx.Response(302, headers={"location": "https://img.example/again.jpg"}))
