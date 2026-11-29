"""Camera stream URLs: what may be opened, and how they are shown to staff.

Stream URLs are opened by OpenCV/FFmpeg on the API server, so they are limited to camera
protocols and may not point at the server itself or at cloud metadata addresses. Campus LAN
addresses stay allowed: that is where IP cameras live. Credentials embedded in the URL
(rtsp://user:pass@host/...) are never returned to the web or desktop app.
"""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit, urlunsplit

ALLOWED_SCHEMES = {"rtsp", "rtsps", "http", "https"}
MASK = "***"
_BLOCKED_HOSTS = {"localhost", "metadata.google.internal", "metadata"}


def _address_blocked(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved


def validate_stream_url(url: str, resolve: bool = False) -> str:
    """Return the trimmed URL or raise ValueError. resolve=True also checks the DNS answer."""
    url = url.strip()
    parts = urlsplit(url)
    if parts.scheme.lower() not in ALLOWED_SCHEMES:
        raise ValueError("Stream URL must start with rtsp://, rtsps://, http:// or https://")
    host = (parts.hostname or "").lower()
    if not host:
        raise ValueError("Stream URL must include the camera's address")
    if host in _BLOCKED_HOSTS or host.endswith(".localhost"):
        raise ValueError("Stream URL may not point at the server itself")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None and _address_blocked(literal):
        raise ValueError("Stream URL points to a loopback, link-local or reserved address")
    if resolve and literal is None:
        try:
            infos = socket.getaddrinfo(host, parts.port or 554)
        except (socket.gaierror, UnicodeError) as exc:
            raise ValueError("Camera address could not be resolved") from exc
        for info in infos:
            if _address_blocked(ipaddress.ip_address(info[4][0].split("%", 1)[0])):
                raise ValueError("Stream URL resolves to a loopback, link-local or reserved address")
    return url


def mask_stream_url(url: str | None) -> str | None:
    """rtsp://admin:secret@10.0.0.5/live -> rtsp://***:***@10.0.0.5/live"""
    if not url:
        return url
    try:
        parts = urlsplit(url)
        if not (parts.username or parts.password):
            return url
        host = parts.hostname or ""
        if ":" in host:
            host = f"[{host}]"
        netloc = f"{MASK}:{MASK}@{host}" + (f":{parts.port}" if parts.port else "")
        return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
    except ValueError:
        return f"{MASK}"
