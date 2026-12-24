"""Fetch public web pages only. Lead URLs are untrusted input (SSRF risk)."""

import http.client
import ipaddress
import socket
import ssl
import time
from dataclasses import dataclass
from urllib.parse import quote, urljoin, urlsplit

USER_AGENT = "SystivoraOS-Audit/1.0"
TIMEOUT = 8
TOTAL_SECONDS = 15
MAX_BYTES = 1_000_000
MAX_REDIRECTS = 5
PORTS = {"http": 80, "https": 443}
# IPv6 ranges that can carry a private IPv4 address inside them.
TUNNELS = tuple(ipaddress.ip_network(n) for n in ("64:ff9b::/96", "64:ff9b:1::/48", "2002::/16"))


class FetchError(Exception):
    pass


class BlockedAddress(FetchError):
    pass


@dataclass
class Page:
    url: str
    status: int
    content_type: str
    text: str


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if ip.version == 6:
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif any(ip in network for network in TUNNELS):
            return False
    return ip.is_global and not ip.is_multicast


def resolve(url: str):
    """Return (parts, ip). Raises unless every address of the host is public."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as error:
        raise BlockedAddress("The address is not a valid URL.") from error
    default = PORTS.get(parts.scheme)
    if not default or not parts.hostname or parts.username or parts.password:
        raise BlockedAddress("Only plain http and https addresses are allowed.")
    if port not in (None, default):
        raise BlockedAddress("Non-standard ports are not allowed.")
    try:
        found = socket.getaddrinfo(parts.hostname, default, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as error:
        raise FetchError("The domain name could not be resolved.") from error
    addresses = [item[4][0] for item in found]
    if not addresses or not all(is_public(a) for a in addresses):
        raise BlockedAddress("The address points to a private or internal network.")
    return parts, addresses[0]


def _connect(parts, ip):
    """Connect to the address that was checked, so DNS cannot change it afterwards."""
    port = parts.port or PORTS[parts.scheme]
    connection = http.client.HTTPConnection(parts.hostname, port, timeout=TIMEOUT)
    sock = socket.create_connection((ip, port), timeout=TIMEOUT)
    if parts.scheme == "https":
        try:
            context = ssl.create_default_context()
            sock = context.wrap_socket(sock, server_hostname=parts.hostname)
        except OSError:
            sock.close()
            raise
    connection.sock = sock
    return connection


def _request(url, method, deadline):
    parts, ip = resolve(url)
    path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=-._~")
    if parts.query:
        path += "?" + quote(parts.query, safe="=&%:@/?!$'()*+,;-._~")
    connection = None
    try:
        connection = _connect(parts, ip)
        headers = {"User-Agent": USER_AGENT, "Accept": "text/html", "Accept-Encoding": "identity"}
        connection.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        connection.putheader("Host", parts.netloc.encode("idna").decode())
        for key, value in headers.items():
            connection.putheader(key, value)
        connection.endheaders()
        response = connection.getresponse()
        body = bytearray()
        while method == "GET" and len(body) < MAX_BYTES:
            if time.monotonic() > deadline:
                raise FetchError("The page took too long to download.")
            chunk = response.read1(65536)
            if not chunk:
                break
            body += chunk
        charset = response.headers.get_content_charset() or "utf-8"
        try:
            text = bytes(body[:MAX_BYTES]).decode(charset, "replace")
        except LookupError:
            text = bytes(body[:MAX_BYTES]).decode("utf-8", "replace")
        return response.status, response.headers, text
    except (OSError, http.client.HTTPException, ValueError) as error:
        raise FetchError(f"Connection failed ({type(error).__name__}).") from error
    finally:
        if connection:
            connection.close()


def fetch(url: str, method: str = "GET") -> Page:
    deadline = time.monotonic() + TOTAL_SECONDS
    for _ in range(MAX_REDIRECTS + 1):
        status, headers, text = _request(url, method, deadline)
        location = headers.get("Location")
        if status in (301, 302, 303, 307, 308) and location:
            url = urljoin(url, location)  # checked again on the next pass
            continue
        return Page(url, status, headers.get_content_type(), text)
    raise FetchError("Too many redirects.")
