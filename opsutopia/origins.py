"""Explicit public-origin support for proxies that rewrite Host."""

import os
from urllib.parse import urlsplit


def canonical_origin(value):
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            return None
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        return parsed.scheme, parsed.hostname.lower(), port
    except ValueError:
        return None


def origin_allowed(origin, host):
    if not origin:
        return True  # Non-browser clients retain their existing authentication path.
    normalized = canonical_origin(origin)
    if normalized is None:
        return False
    if normalized == canonical_origin(normalized[0] + "://" + (host or "")):
        return True
    configured = os.getenv("OPSUTOPIA_PUBLIC_ORIGIN", "")
    return bool(configured) and normalized == canonical_origin(configured)
