import http.cookiejar
import ipaddress
import socket
import threading
from urllib.parse import urljoin, urlparse

import httpcore
import httpx

MAX_HTML_BYTES = 1_500_000
MAX_REDIRECTS = 5

BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "metadata",
    "instance-data",
}

BLOCKED_SUFFIXES = (
    ".local",
    ".internal",
    ".localhost",
    ".arpa",
    ".home",
    ".lan",
    ".corp",
)


def is_public_ip(ip_str: str) -> bool:
    """Return True only if ip_str is a publicly routable global unicast address."""
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False

    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped

    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    ):
        return False

    if isinstance(ip, ipaddress.IPv4Address):
        # Block CGNAT 100.64.0.0/10 and Benchmarking 198.18.0.0/15 explicitly
        if ip in ipaddress.IPv4Network("100.64.0.0/10"):
            return False
        if ip in ipaddress.IPv4Network("198.18.0.0/15"):
            return False

    return ip.is_global


def normalize_domain(url: str) -> str:
    """Extract canonical lowercase domain without leading www."""
    raw = (url or "").strip()
    if not raw:
        return ""
    if not raw.startswith(("http://", "https://")):
        raw = "https://" + raw
    parsed = urlparse(raw)
    host = (parsed.hostname or "").lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    return host


def validate_url_syntax(url: str) -> str:
    """Validate URL scheme, credentials, port, and hostname syntax."""
    candidate = (url or "").strip()
    if not candidate:
        raise ValueError("Website URL is empty")
    if "://" in candidate:
        if not candidate.lower().startswith(("https://", "http://")):
            raise ValueError("Only HTTP and HTTPS websites are supported")
    elif ":" in candidate.split("/", 1)[0] and not candidate.split("/", 1)[0].split(":")[1].isdigit():
        raise ValueError("Only HTTP and HTTPS websites are supported")
    else:
        candidate = "https://" + candidate

    parsed = urlparse(candidate)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("Only HTTP and HTTPS websites are supported")
    if not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Invalid website URL")
    if parsed.port not in (None, 80, 443):
        raise ValueError("Website uses an unsupported port")

    hostname = parsed.hostname.lower().rstrip(".")
    if hostname in BLOCKED_HOSTNAMES or hostname.endswith(BLOCKED_SUFFIXES):
        raise ValueError("Internal or reserved hostnames are blocked")

    # Reject raw non-public IP literals immediately
    try:
        ipaddress.ip_address(hostname)
        if not is_public_ip(hostname):
            raise ValueError("Private or non-public IP destinations are blocked")
    except ValueError as exc:
        # Either invalid IP (normal domain name) or blocked IP error
        if "blocked" in str(exc):
            raise

    return candidate


def resolve_and_validate_host(hostname: str, port: int) -> str:
    """Resolve hostname via DNS, verify all IPs are public, and return a pinned IP."""
    clean_host = hostname.lower().rstrip(".")
    if clean_host in BLOCKED_HOSTNAMES or clean_host.endswith(BLOCKED_SUFFIXES):
        raise ValueError("Internal or reserved hostnames are blocked")

    try:
        ipaddress.ip_address(clean_host)
        if not is_public_ip(clean_host):
            raise ValueError("Private or non-public IP destinations are blocked")
        return clean_host
    except ValueError as exc:
        if "blocked" in str(exc):
            raise

    try:
        addresses = socket.getaddrinfo(clean_host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError("Website hostname could not be resolved") from exc

    if not addresses:
        raise ValueError("Website hostname resolved to no addresses")

    validated_ips: list[str] = []
    for addr in addresses:
        ip_str = addr[4][0].split("%", 1)[0]
        if not is_public_ip(ip_str):
            raise ValueError("Private or non-public website destinations are blocked")
        validated_ips.append(ip_str)

    # Prefer IPv4: many home networks resolve IPv6 addresses they cannot actually reach.
    return next((ip for ip in validated_ips if ":" not in ip), validated_ips[0])


def validate_public_url(url: str) -> str:
    """Validate URL syntax and verify all DNS resolutions are public."""
    clean_url = validate_url_syntax(url)
    parsed = urlparse(clean_url)
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    resolve_and_validate_host(parsed.hostname or "", port)
    return clean_url


class SSRFSafeNetworkBackend(httpcore.SyncBackend):
    """Custom httpcore backend that pins TCP connections to validated public IPs."""

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options=None,
    ):
        pinned_ip = resolve_and_validate_host(host, port)
        return super().connect_tcp(
            pinned_ip,
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )


class _PinnedPublicTransport(httpx.HTTPTransport):
    """httpx Transport enforcing SSRFSafeNetworkBackend on every socket connect."""

    def __init__(self):
        super().__init__(http1=True, http2=False, retries=0)
        ssl_context = httpx.create_ssl_context(verify=True)
        self._pool = httpcore.ConnectionPool(
            ssl_context=ssl_context,
            max_connections=60,
            max_keepalive_connections=10,
            keepalive_expiry=10,
            http1=True,
            http2=False,
            network_backend=SSRFSafeNetworkBackend(),
        )


_USER_AGENT = "Mozilla/5.0 (compatible; ClientBean/3.1; business research)"
_shared_client: httpx.Client | None = None
_client_lock = threading.Lock()


class _NoCookies(http.cookiejar.DefaultCookiePolicy):
    def set_ok(self, cookie, request):
        return False


def _client() -> httpx.Client:
    """One client for the whole app. Building a TLS context per page was the slowest part of a hunt."""
    global _shared_client
    with _client_lock:
        if _shared_client is None:
            _shared_client = httpx.Client(
                transport=_PinnedPublicTransport(),
                follow_redirects=False,
                trust_env=False,
                cookies=http.cookiejar.CookieJar(policy=_NoCookies()),
                headers={
                    "User-Agent": _USER_AGENT,
                    "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.9",
                },
            )
        return _shared_client


def safe_fetch_html(
    url: str,
    max_bytes: int = MAX_HTML_BYTES,
    max_redirects: int = MAX_REDIRECTS,
    timeout: float = 12.0,
) -> tuple[str, str]:
    """
    Fetch an HTML page with SSRF/DNS-rebinding protection, bounded redirects and content-type checks.
    Pages larger than max_bytes are cut off rather than rejected. Returns (final_url, html_text).
    """
    current_url = validate_public_url(url)
    client = _client()
    for _ in range(max_redirects + 1):
        with client.stream("GET", current_url, timeout=timeout) as response:
            if response.is_redirect:
                location = response.headers.get("location")
                if not location:
                    raise ValueError("Website returned an invalid redirect")
                current_url = validate_public_url(urljoin(current_url, location))
                continue

            response.raise_for_status()
            content_type = response.headers.get("content-type", "").lower()
            if "text/html" not in content_type and "application/xhtml+xml" not in content_type:
                raise ValueError("Website did not return an HTML page")

            chunks: list[bytes] = []
            total = 0
            for chunk in response.iter_bytes(chunk_size=16384):
                chunks.append(chunk)
                total += len(chunk)
                if total >= max_bytes:
                    break

            try:
                html = b"".join(chunks).decode(response.encoding or "utf-8", errors="replace")
            except LookupError:
                html = b"".join(chunks).decode("utf-8", errors="replace")
            return str(response.url), html

    raise ValueError("Website exceeded maximum redirect limit")
