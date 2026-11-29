from __future__ import annotations

import asyncio
import base64
import hmac
import ipaddress
import logging
import os
import socket
from dataclasses import dataclass

log = logging.getLogger("reverselens.egress-proxy")
HEADER_LIMIT = 16 * 1024
TUNNEL_IDLE_SECONDS = 60
MAX_TUNNEL_BYTES = 100 * 1024 * 1024
CHUNK_BYTES = 64 * 1024


class ProxyDenied(ValueError):
    pass


@dataclass(frozen=True)
class ConnectTarget:
    host: str
    port: int


def parse_connect_target(authority: str) -> ConnectTarget:
    """Parse CONNECT authority-form; only explicit TLS port 443 is accepted."""
    if not authority or any(char in authority for char in "/?#@\x00\\"):
        raise ProxyDenied("Invalid CONNECT destination")
    try:
        if authority.startswith("["):
            closing = authority.find("]")
            if closing < 0 or authority[closing + 1:closing + 2] != ":":
                raise ProxyDenied("Invalid IPv6 CONNECT authority")
            host = authority[1:closing]
            port_text = authority[closing + 2:]
            ipaddress.IPv6Address(host)
        else:
            host, sep, port_text = authority.rpartition(":")
            if not sep or not host:
                raise ProxyDenied("CONNECT destination must include a port")
            try:
                ipaddress.ip_address(host)
            except ValueError:
                host = host.encode("idna").decode("ascii").lower().rstrip(".")
                if not host or len(host) > 253 or any(not label or len(label) > 63 for label in host.split(".")):
                    raise ProxyDenied("Invalid destination hostname")
                if any(not (label[0].isalnum() and label[-1].isalnum()) or
                       any(not (char.isalnum() or char == "-") for char in label)
                       for label in host.split(".")):
                    raise ProxyDenied("Invalid destination hostname")
        port = int(port_text)
    except (UnicodeError, ValueError) as exc:
        if isinstance(exc, ProxyDenied):
            raise
        raise ProxyDenied("Invalid CONNECT destination") from exc
    if port != 443:
        raise ProxyDenied("Only HTTPS CONNECT on port 443 is allowed")
    return ConnectTarget(host, port)


def authorize_proxy_header(header: str, expected_secret: str) -> set[str]:
    """The browser supplies its per-job exact-host allowlist in proxy credentials."""
    if not header or not header.lower().startswith("basic "):
        raise ProxyDenied("Proxy authentication is required")
    try:
        decoded = base64.b64decode(header.split(None, 1)[1], validate=True).decode("utf-8")
        username, separator, password = decoded.partition(":")
    except Exception as exc:
        raise ProxyDenied("Invalid proxy credentials") from exc
    if not separator or not hmac.compare_digest(password, expected_secret):
        raise ProxyDenied("Proxy authentication rejected")
    requested = {item.strip().lower().rstrip(".") for item in username.split(",") if item.strip()}
    if not requested or len(requested) > 20:
        raise ProxyDenied("Proxy credentials contain an invalid host allowlist")
    return requested


def validate_connect_scope(target: ConnectTarget, allowed_hosts: set[str]) -> None:
    normalized = target.host.lower().rstrip(".")
    if normalized not in allowed_hosts:
        raise ProxyDenied("CONNECT host is outside the configured exact-host allowlist")


def resolve_public_addresses(host: str, port: int = 443, resolver=socket.getaddrinfo) -> list[str]:
    """Resolve once; reject mixed/private answers and return numeric addresses to pin the socket."""
    try:
        literal = ipaddress.ip_address(host)
        addresses = [str(literal)]
    except ValueError:
        answers = resolver(host, port, type=socket.SOCK_STREAM)
        addresses = sorted({answer[4][0].split("%", 1)[0] for answer in answers})
    if not addresses:
        raise ProxyDenied("Destination did not resolve")
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if not ip.is_global:
            raise ProxyDenied("Destination resolved to a non-public address")
    return addresses


async def _relay(reader: asyncio.StreamReader, writer: asyncio.StreamWriter,
                 max_bytes: int, idle_seconds: int) -> int:
    transferred = 0
    while transferred < max_bytes:
        chunk = await asyncio.wait_for(reader.read(min(CHUNK_BYTES, max_bytes - transferred)), idle_seconds)
        if not chunk:
            break
        writer.write(chunk)
        await writer.drain()
        transferred += len(chunk)
    if transferred >= max_bytes:
        raise ProxyDenied("HTTPS tunnel exceeded the per-direction byte limit")
    # Preserve TLS half-close semantics: the opposite direction may still contain
    # the HTTP response after the browser finishes sending its request.
    if writer.can_write_eof():
        writer.write_eof()
        await writer.drain()
    return transferred


async def _tunnel(client_reader: asyncio.StreamReader, client_writer: asyncio.StreamWriter,
                  host: str, port: int, addresses: list[str]) -> None:
    last_error = None
    remote_reader = remote_writer = None
    # Connect to the numeric answer rather than resolving the hostname again.
    for address in addresses:
        try:
            remote_reader, remote_writer = await asyncio.wait_for(
                asyncio.open_connection(address, port), timeout=5
            )
            break
        except (OSError, asyncio.TimeoutError) as exc:
            last_error = exc
    if remote_reader is None or remote_writer is None:
        raise ProxyDenied("Could not connect to validated destination") from last_error

    client_writer.write(b"HTTP/1.1 200 Connection Established\r\nProxy-Agent: ReverseLens-Egress\r\n\r\n")
    await client_writer.drain()
    try:
        await asyncio.wait_for(asyncio.gather(
            _relay(client_reader, remote_writer, MAX_TUNNEL_BYTES, TUNNEL_IDLE_SECONDS),
            _relay(remote_reader, client_writer, MAX_TUNNEL_BYTES, TUNNEL_IDLE_SECONDS),
        ), timeout=TUNNEL_IDLE_SECONDS * 2 + 5)
    finally:
        remote_writer.close()
        try:
            await remote_writer.wait_closed()
        except OSError:
            pass


async def handle_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter,
                        expected_secret: str, resolver=socket.getaddrinfo) -> None:
    try:
        header = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5)
        if len(header) > HEADER_LIMIT:
            raise ProxyDenied("Proxy request headers exceed the configured limit")
        lines = header.decode("iso-8859-1").split("\r\n")
        request_line = lines[0].split()
        if len(request_line) != 3 or request_line[0].upper() != "CONNECT" or request_line[2] not in {"HTTP/1.0", "HTTP/1.1"}:
            raise ProxyDenied("Only HTTPS CONNECT requests are supported")
        proxy_auth = ""
        for line in lines[1:]:
            name, separator, value = line.partition(":")
            if separator and name.strip().lower() == "proxy-authorization":
                proxy_auth = value.strip()
        target = parse_connect_target(request_line[1])
        allowed_hosts = authorize_proxy_header(proxy_auth, expected_secret)
        validate_connect_scope(target, allowed_hosts)
        addresses = await asyncio.wait_for(
            asyncio.to_thread(resolve_public_addresses, target.host, target.port, resolver),
            timeout=5,
        )
        await _tunnel(reader, writer, target.host, target.port, addresses)
    except (ProxyDenied, asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError, OSError, UnicodeError) as exc:
        message = "Forbidden" if isinstance(exc, ProxyDenied) else "Bad Request"
        try:
            writer.write(f"HTTP/1.1 403 {message}\r\nConnection: close\r\nContent-Length: 0\r\n\r\n".encode())
            await writer.drain()
        except OSError:
            pass
        log.info("Rejected egress request (%s)", type(exc).__name__)
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            pass


async def serve() -> None:
    secret = os.environ.get("REVERSE_LENS_EGRESS_PROXY_TOKEN", "")
    if len(secret) < 32:
        raise RuntimeError("REVERSE_LENS_EGRESS_PROXY_TOKEN must be at least 32 characters")
    host = os.getenv("PROXY_HOST", "0.0.0.0")
    port = int(os.getenv("PROXY_PORT", "3128"))
    semaphore = asyncio.Semaphore(int(os.getenv("PROXY_MAX_CONNECTIONS", "32")))

    async def bounded_client(reader, writer):
        async with semaphore:
            await handle_client(reader, writer, secret)

    server = await asyncio.start_server(
        bounded_client, host, port, limit=HEADER_LIMIT, backlog=64,
    )
    log.info("Restricted HTTPS egress proxy listening on %s:%s", host, port)
    async with server:
        await server.serve_forever()


def main() -> None:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    asyncio.run(serve())


if __name__ == "__main__":
    main()
