"""
Security helpers for PinFetch:
- Strict Pinterest URL & SSRF validation
- ASCII-safe filename sanitization for Content-Disposition
- Signed CSRF token generation & verification
- Same-origin request validation
"""

import ipaddress
import re
import socket
import unicodedata
from urllib.parse import urlparse
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

_MAX_URL_LENGTH = 2048

_PINTEREST_HOST_RE = re.compile(
    r'^(?:[a-z0-9-]+\.)*(?:pinterest\.(?:com|co\.[a-z]{2}|com\.[a-z]{2}|[a-z]{2,3})|pinimg\.com)$',
    re.IGNORECASE,
)
_PIN_IT_HOST_RE = re.compile(r'^(?:[a-z0-9-]+\.)*pin\.it$', re.IGNORECASE)


def is_public_ip(ip_str: str) -> bool:
    """Return True only if ip_str is a globally routable public IP address."""
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def is_allowed_pinterest_host(hostname: str, allow_pin_it: bool = True) -> bool:
    """Check whether hostname belongs to an official Pinterest or pinimg domain."""
    if not hostname:
        return False
    host = hostname.strip().rstrip(".").lower()
    if _PINTEREST_HOST_RE.match(host):
        return True
    if allow_pin_it and _PIN_IT_HOST_RE.match(host):
        return True
    return False


def validate_pinterest_url(
    raw_url: str,
    *,
    allow_pin_it: bool = True,
    require_https: bool = False,
    resolve_dns: bool = True,
) -> tuple[bool, str]:
    """
    Validate that raw_url is a safe, public Pinterest URL.
    Returns (is_valid, normalized_url_or_error_message).
    """
    if not raw_url or not isinstance(raw_url, str):
        return False, "Missing URL."

    url = raw_url.strip()
    if len(url) > _MAX_URL_LENGTH or any(ord(c) < 32 for c in url):
        return False, "Invalid URL format."

    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    try:
        parsed = urlparse(url)
    except Exception:
        return False, "Malformed URL."

    allowed_schemes = ("https",) if require_https else ("http", "https")
    if parsed.scheme.lower() not in allowed_schemes:
        return False, "Unsupported URL scheme."

    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        return False, "Invalid URL authority."

    hostname = parsed.hostname
    if not hostname or not is_allowed_pinterest_host(hostname, allow_pin_it=allow_pin_it):
        return False, "URL must belong to an official Pinterest domain."

    if parsed.port not in (None, 80, 443):
        return False, "Invalid URL port."

    if resolve_dns:
        try:
            addr_info = socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
        except socket.gaierror:
            return False, "Could not resolve Pinterest hostname."
        ips = {entry[4][0] for entry in addr_info if entry and entry[4]}
        if not ips or not all(is_public_ip(ip) for ip in ips):
            return False, "Blocked non-public network address."

    return True, url


def sanitize_filename(filename: str, fallback: str = "pinterest_video") -> str:
    """Make filename ASCII-safe for HTTP Content-Disposition headers."""
    ascii_name = unicodedata.normalize("NFKD", filename or "").encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r'[\\/*?:"<>|]', "", ascii_name)
    cleaned = re.sub(r'\s+', "_", cleaned).strip("._")
    return (cleaned or fallback)[:80]


def is_same_origin(origin_or_referer: str | None, request_host: str) -> bool:
    """Verify Origin/Referer host matches request_host when provided."""
    if not origin_or_referer:
        return True
    origin_host = urlparse(origin_or_referer).netloc.lower()
    req_host = (request_host or "").lower()
    return not (origin_host and req_host and origin_host != req_host)


class CsrfManager:
    """Stateless signed CSRF token generator and verifier."""

    def __init__(self, secret_key: str, salt: str = "pinfetch-csrf"):
        self._serializer = URLSafeTimedSerializer(secret_key, salt=salt)

    def generate(self, purpose: str = "form") -> str:
        return self._serializer.dumps(purpose)

    def verify(self, token: str, max_age: int = 7200) -> bool:
        try:
            self._serializer.loads(token or "", max_age=max_age)
            return True
        except (BadSignature, SignatureExpired):
            return False
