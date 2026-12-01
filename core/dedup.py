"""Canonical URL and near-title deduplication."""
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
import re

TRACKING = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "gclid", "fbclid"}


def canonical_url(url):
    p = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
             if k.lower() not in TRACKING and not k.lower().startswith("utm_")]
    host = (p.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = p.path.rstrip("/") or "/"
    return urlunsplit((p.scheme.lower(), host, path, urlencode(query), ""))


def deduplicate(results):
    output, seen_urls, seen_titles = [], set(), set()
    for result in results:
        url = canonical_url(result.url)
        title = re.sub(r"[^a-z0-9]+", " ", result.title.lower()).strip()
        if not url or url in seen_urls or (title and title in seen_titles):
            continue
        seen_urls.add(url)
        if title:
            seen_titles.add(title)
        output.append(result)
    return output
