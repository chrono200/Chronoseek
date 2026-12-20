"""Canonical URL normalisation and conservative duplicate detection."""
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
import re

TRACKING = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "gclid", "fbclid", "msclkid",
}


def canonical_url(url):
    """Return a stable HTTP(S) URL key, or an empty string for unsafe syntax."""
    try:
        parsed = urlsplit((url or "").strip())
        scheme = parsed.scheme.lower()
        if scheme not in ("http", "https") or not parsed.hostname:
            return ""
        if parsed.username is not None or parsed.password is not None:
            return ""
        host = parsed.hostname.lower().rstrip(".")
        if host.startswith("www."):
            host = host[4:]
        port = parsed.port
        if port is not None and not 1 <= port <= 65535:
            return ""
        if any(ord(char) <= 32 or ord(char) == 127 for char in url) or "\\" in url:
            return ""
        if ":" in host:  # Preserve IPv6 URL authority brackets.
            host = "[" + host + "]"
        if port is not None and (scheme, port) not in (("http", 80), ("https", 443)):
            authority = f"{host}:{port}"
        else:
            authority = host
        query = [
            (key, value)
            for key, value in parse_qsl(parsed.query, keep_blank_values=True)
            if key.lower() not in TRACKING and not key.lower().startswith("utm_")
        ]
        query.sort()
        path = re.sub(r"/{2,}", "/", parsed.path or "/").rstrip("/") or "/"
        return urlunsplit((scheme, authority, path, urlencode(query), ""))
    except (TypeError, ValueError):
        return ""


def _title_key(title):
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def deduplicate(results):
    """Collapse the same URL and same-host title duplicates.

    Identical titles on different hosts are retained: separate publishers may
    have distinct pages with generic titles such as "Getting started".
    Input order is respected, so callers can rank first to preserve the best
    provider's copy of a duplicate URL.
    """
    output, seen_urls, seen_titles = [], set(), set()
    for result in results:
        url = canonical_url(result.url)
        if not url or url in seen_urls:
            continue
        host = urlsplit(url).hostname or ""
        title = _title_key(result.title)
        title_key = (host, title)
        if title and title_key in seen_titles:
            continue
        seen_urls.add(url)
        if title:
            seen_titles.add(title_key)
        output.append(result)
    return output
