"""URL canonicalization used for duplicate detection.

The original URL is always preserved on the Article; this module only produces
a stable comparison key.
"""

from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Tracking/session parameters that never identify an article.
TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "utm_id", "utm_name", "utm_reader", "utm_referrer", "utm_social",
    "fbclid", "gclid", "gclsrc", "dclid", "msclkid", "twclid", "igshid",
    "mc_cid", "mc_eid", "mkt_tok", "vero_id", "_hsenc", "_hsmi",
    "ref", "ref_src", "referrer", "source", "cmpid", "campaign",
    "spm", "yclid", "s_cid", "trk", "nb", "guccounter",
}

_DEFAULT_PORTS = {"http": "80", "https": "443"}
_INDEX_FILES = {"/index.html", "/index.htm", "/index.php"}


def _is_tracking_param(name: str) -> bool:
    lowered = name.lower()
    return lowered in TRACKING_PARAMS or lowered.startswith("utm_")


def canonicalize_url(url: str) -> str:
    """Return a normalized http(s) URL, raising ValueError for invalid input."""
    if not isinstance(url, str) or not url.strip():
        raise ValueError("URL must be a non-empty string")

    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"}:
        raise ValueError(f"unsupported URL scheme: {parts.scheme!r}")
    hostname = (parts.hostname or "").lower().rstrip(".")
    if not hostname:
        raise ValueError(f"URL has no host: {url!r}")

    try:
        port = parts.port
    except ValueError as exc:  # invalid port
        raise ValueError(f"invalid URL port: {url!r}") from exc
    netloc = hostname
    if port and str(port) != _DEFAULT_PORTS[scheme]:
        netloc = f"{hostname}:{port}"

    path = parts.path or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    for index_file in _INDEX_FILES:
        if path.lower().endswith(index_file):
            path = path[: -len(index_file)] or "/"
            break

    query_pairs = [
        (name, value)
        for name, value in parse_qsl(parts.query, keep_blank_values=True)
        if not _is_tracking_param(name)
    ]
    query = urlencode(sorted(query_pairs))

    return urlunsplit((scheme, netloc, path, query, ""))


def same_site(url_a: str, url_b: str) -> bool:
    try:
        host_a = (urlsplit(url_a).hostname or "").lower()
        host_b = (urlsplit(url_b).hostname or "").lower()
    except ValueError:
        return False
    return bool(host_a) and host_a == host_b
