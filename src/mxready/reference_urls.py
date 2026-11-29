from __future__ import annotations

import re
from urllib.parse import quote, urlsplit, urlunsplit

_HOST = re.compile(r"[a-z0-9._-]+|\[[0-9a-f:.]+\]", re.IGNORECASE | re.ASCII)
_INVALID_URL_CHARACTERS = re.compile(r"[\s\\\x00-\x1f\x7f-\x9f]")
# Keep URI delimiters and existing escapes. Encode parentheses for Markdown link destinations.
_URI_SAFE = ":/?#[]@!$&'*+,;=%"


def https_reference_url(value: str) -> str | None:
    """Return an encoded HTTPS reference without credentials or an explicit port."""
    if not value.startswith("https://") or _INVALID_URL_CHARACTERS.search(value):
        return None
    try:
        url = urlsplit(value)
        hostname = url.hostname
        if not hostname or url.netloc.lower() not in (hostname, f"[{hostname}]"):
            return None
        authority = url.netloc.encode("idna").decode("ascii")
        if not _HOST.fullmatch(authority):
            return None
        normalized = urlunsplit((url.scheme, authority, url.path, url.query, url.fragment))
        return quote(normalized, safe=_URI_SAFE)
    except ValueError:
        return None
