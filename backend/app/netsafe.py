"""SSRF-safe address rules shared by every outbound fetch of a user- or model-supplied link.

Two callers use them: Check a job's link intake (`backend/app/services/intake.py`) and the company-discovery
experiment (`ingest/discovery/net.py`). Both resolve a host ONCE, refuse it if any address is not public, and
send the request to that checked address (the name travels in the Host header and TLS SNI), so a DNS-rebinding
answer can't swap the address between the check and the request.

Plain functions, standard library only, no settings and no network beyond the one DNS lookup in `resolve_host`.
"""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit, urlunsplit


@dataclass
class HttpResponse:
    """One HTTP hop. `body` is at most the cap plus one chunk, so the caller can tell it was cut."""

    status: int
    headers: dict[str, str]  # lower-case names
    body: bytes


class PinnedGetTransport(Protocol):
    """What both outbound callers need from the network: resolve a host once, and GET one URL from the address
    that was checked (`ip`), without following redirects."""

    def resolve(self, host: str) -> list[str]: ...

    def get(self, url: str, ip: str, max_bytes: int, timeout: float) -> HttpResponse: ...


def resolve_host(host: str) -> list[str]:
    """Every address the host resolves to for HTTPS (sorted, de-duplicated); [] when the name does not resolve."""
    try:
        return sorted({info[4][0] for info in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)})
    except (socket.gaierror, UnicodeError):
        return []


# NAT64 prefixes (RFC 6052 well-known, RFC 8215 local-use): the gateway turns the last 32 bits into an IPv4
# address, which may be private or loopback. Python counts 64:ff9b::/96 as global, so they are refused here.
NAT64_NETWORKS = (ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("64:ff9b:1::/48"))


def public_ip(value: str) -> bool:
    """True only for a global unicast address: no private, loopback, link-local, carrier NAT, reserved or
    multicast address, including IPv4 hidden inside IPv6 (::ffff:127.0.0.1) and NAT64 (64:ff9b::7f00:1)."""
    try:
        ip = ipaddress.ip_address(value.split("%")[0])  # drop an IPv6 zone id
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:  # ::ffff:127.0.0.1 is 127.0.0.1
        ip = ip.ipv4_mapped
    if any(ip in net for net in NAT64_NETWORKS):  # 64:ff9b::7f00:1 reaches 127.0.0.1 through a NAT64 gateway
        return False
    return ip.is_global and not ip.is_multicast


def pick_address(addresses: list[str]) -> str:
    """IPv4 first: many hosts (and containers) have no IPv6 route."""
    return next((a for a in addresses if ":" not in a), addresses[0])


def pinned_url(url: str, ip: str) -> str:
    """The same https URL with its host replaced by the checked address (IPv6 in brackets), fragment dropped."""
    parts = urlsplit(url)
    return urlunsplit(("https", f"[{ip}]" if ":" in ip else ip, parts.path or "/", parts.query, ""))
