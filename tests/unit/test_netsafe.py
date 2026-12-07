"""backend/app/netsafe.py: the address rules link intake and company discovery share. No network: resolve_host
is checked with socket.getaddrinfo patched."""

import socket

import pytest

from backend.app import netsafe
from backend.app.services import intake
from ingest.discovery import net


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "100.64.0.1", "::1",
                                "fe80::1%eth0", "::ffff:127.0.0.1", "224.0.0.1", "0.0.0.0", "not-an-ip",
                                "64:ff9b::7f00:1", "64:ff9b:1::a00:1"])  # NAT64 of loopback / private
def test_public_ip_refuses_every_non_public_address(ip):
    assert netsafe.public_ip(ip) is False


@pytest.mark.parametrize("ip", ["8.8.8.8", "2606:4700:4700::1111", "::ffff:8.8.8.8"])
def test_public_ip_accepts_global_unicast(ip):
    assert netsafe.public_ip(ip) is True


def test_pick_address_prefers_ipv4():
    assert netsafe.pick_address(["2606:4700::1", "104.16.0.1"]) == "104.16.0.1"
    assert netsafe.pick_address(["2606:4700::1"]) == "2606:4700::1"


def test_pinned_url_swaps_host_keeps_path_and_query_drops_fragment():
    assert netsafe.pinned_url("https://jobs.lever.co/acme/1?x=1#top", "1.2.3.4") == "https://1.2.3.4/acme/1?x=1"
    assert netsafe.pinned_url("https://h.example", "2606:4700::1") == "https://[2606:4700::1]/"


def test_resolve_host_dedupes_sorts_and_returns_empty_on_failure(monkeypatch):
    infos = [(None, None, None, "", ("5.6.7.8", 443)), (None, None, None, "", ("1.2.3.4", 443)),
             (None, None, None, "", ("5.6.7.8", 443))]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: infos)
    assert netsafe.resolve_host("example.com") == ["1.2.3.4", "5.6.7.8"]

    def fail(*a, **k):
        raise socket.gaierror("no such host")

    monkeypatch.setattr(socket, "getaddrinfo", fail)
    assert netsafe.resolve_host("nope.invalid") == []


def test_both_fetchers_use_the_shared_rules():
    """One implementation: link intake and discovery resolve through the same function."""
    assert intake.public_ip is netsafe.public_ip and net.public_ip is netsafe.public_ip
    assert intake.pick_address is netsafe.pick_address and net.pick_address is netsafe.pick_address
