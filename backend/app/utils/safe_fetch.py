"""FakeShield Backend — Safe image download.

The image endpoint downloads URLs that users send it, so it must not be
usable to reach the server's own network (SSRF): only http(s), only public
IP addresses (checked again on every redirect), and a hard size cap.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from typing import Callable, Optional
from urllib.parse import urljoin, urlparse

import httpx

MAX_REDIRECTS = 3


class FetchError(Exception):
    """A user-facing reason the image could not be fetched."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def is_public_ip(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_global and not addr.is_multicast


Resolver = Callable[[str], list[str]]


def _resolve(host: str) -> list[str]:
    infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    return list({info[4][0] for info in infos})


async def validate_url(url: str, resolver: Optional[Resolver] = None) -> None:
    """Raise FetchError unless the URL is http(s) and every address is public."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise FetchError("Only http and https image URLs are supported.")
    host = parsed.hostname
    if not host:
        raise FetchError("The image URL has no host.")

    resolver = resolver or _resolve
    try:
        ips = await asyncio.get_running_loop().run_in_executor(None, resolver, host)
    except (socket.gaierror, UnicodeError):
        raise FetchError("The image host could not be found.")
    if not ips or not all(is_public_ip(ip) for ip in ips):
        raise FetchError("The image URL points to a private or local address.")


async def fetch_image(
    url: str,
    max_bytes: int,
    timeout: float = 6.0,
    client: Optional[httpx.AsyncClient] = None,
    resolver: Optional[Resolver] = None,
) -> bytes:
    """Download an image with SSRF checks, manual redirects and a size cap."""
    own_client = client is None
    client = client or httpx.AsyncClient(timeout=timeout, follow_redirects=False)
    try:
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            await validate_url(current, resolver)
            async with client.stream("GET", current, headers={"User-Agent": "FakeShield/2.0"}) as resp:
                if resp.is_redirect:
                    location = resp.headers.get("location")
                    if not location:
                        raise FetchError("The image URL redirected without a target.", 502)
                    current = urljoin(current, location)
                    continue
                if resp.status_code >= 400:
                    raise FetchError(f"The image server answered {resp.status_code}.", 502)
                content_type = resp.headers.get("content-type", "")
                if not content_type.startswith("image/"):
                    raise FetchError(f"The URL did not return an image (content-type: {content_type or 'none'}).")
                declared = resp.headers.get("content-length")
                if declared and declared.isdigit() and int(declared) > max_bytes:
                    raise FetchError("The image is too large to analyse.", 413)
                chunks: list[bytes] = []
                size = 0
                async for chunk in resp.aiter_bytes():
                    size += len(chunk)
                    if size > max_bytes:
                        raise FetchError("The image is too large to analyse.", 413)
                    chunks.append(chunk)
                return b"".join(chunks)
        raise FetchError("The image URL redirected too many times.", 502)
    except httpx.HTTPError as e:
        raise FetchError(f"Failed to fetch image: {e.__class__.__name__}", 502)
    finally:
        if own_client:
            await client.aclose()
