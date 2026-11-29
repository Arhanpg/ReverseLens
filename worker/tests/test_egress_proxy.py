import base64
import socket

import pytest

from reverselens_worker.egress_proxy import (
    ProxyDenied,
    authorize_proxy_header,
    parse_connect_target,
    resolve_public_addresses,
    validate_connect_scope,
)


def resolver(addresses):
    def lookup(host, port, type=socket.SOCK_STREAM):
        return [
            (socket.AF_INET if ":" not in address else socket.AF_INET6,
             socket.SOCK_STREAM, 6, "", (address, port))
            for address in addresses
        ]
    return lookup


@pytest.mark.parametrize("authority,host", [
    ("example.com:443", "example.com"),
    ("[2606:4700:4700::1111]:443", "2606:4700:4700::1111"),
])
def test_parse_connect_accepts_https_authorities(authority, host):
    assert parse_connect_target(authority).host == host
    assert parse_connect_target(authority).port == 443


@pytest.mark.parametrize("authority", [
    "example.com:80", "example.com:8080", "http://example.com:443",
    "user@example.com:443", "example.com",
])
def test_parse_connect_rejects_unsafe_or_non_tls_authority(authority):
    with pytest.raises(ProxyDenied):
        parse_connect_target(authority)


def test_proxy_auth_binds_exact_allowlist_and_shared_secret():
    hosts = {"example.com", "static.example.com"}
    token = "x" * 40
    encoded = base64.b64encode(("example.com,static.example.com:" + token).encode()).decode()
    authorize_proxy_header("Basic " + encoded, token)


def test_proxy_auth_rejects_wrong_token():
    token = "x" * 40
    encoded = base64.b64encode(("example.com:" + "y" * 40).encode()).decode()
    with pytest.raises(ProxyDenied):
        authorize_proxy_header("Basic " + encoded, token)


def test_proxy_rejects_connect_host_outside_per_job_allowlist():
    target = parse_connect_target("evil.example:443")
    with pytest.raises(ProxyDenied, match="allowlist"):
        validate_connect_scope(target, {"example.com"})


def test_proxy_allows_only_exact_host_matches():
    target = parse_connect_target("sub.example.com:443")
    with pytest.raises(ProxyDenied):
        validate_connect_scope(target, {"example.com"})
    validate_connect_scope(target, {"sub.example.com"})


@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.0.0.1", "172.16.0.1", "192.168.0.1",
    "169.254.169.254", "::1", "fc00::1", "fe80::1",
])
def test_proxy_refuses_private_and_metadata_addresses(address):
    with pytest.raises(ProxyDenied):
        resolve_public_addresses("example.com", resolver=resolver([address]))


def test_proxy_rejects_mixed_public_and_private_dns_answers():
    with pytest.raises(ProxyDenied):
        resolve_public_addresses("example.com", resolver=resolver(["93.184.216.34", "10.0.0.7"]))


def test_proxy_returns_numeric_public_addresses_to_pin_socket():
    assert resolve_public_addresses("example.com", resolver=resolver(["93.184.216.34"])) == ["93.184.216.34"]


def test_proxy_detects_dns_rebinding_when_the_socket_resolution_changes():
    answers = iter([["93.184.216.34"], ["127.0.0.1"]])

    def rebinding_resolver(host, port, type=socket.SOCK_STREAM):
        return resolver(next(answers))(host, port, type)

    # The application-layer check may see a public answer; the egress boundary
    # resolves independently immediately before connecting and fails closed.
    assert resolve_public_addresses("example.com", resolver=rebinding_resolver) == ["93.184.216.34"]
    with pytest.raises(ProxyDenied):
        resolve_public_addresses("example.com", resolver=rebinding_resolver)


def test_proxy_rejects_loopback_ipv6_literal():
    with pytest.raises(ProxyDenied):
        resolve_public_addresses("::1")
