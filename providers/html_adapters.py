"""Lightweight multi-provider HTML adapters.

Search pages are unstable and may block automation. Adapters fail explicitly
instead of manufacturing result records from navigation or challenge pages.
"""
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin, urlparse, parse_qs
from urllib.request import Request, urlopen
from html import unescape
import ipaddress
import re

from .base import SearchResult

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
ENGINE_DOMAINS = ("bing.com", "duckduckgo.com", "brave.com", "mojeek.com", "yahoo.com")


def _is_domain_or_subdomain(host, domain):
    host = (host or "").lower().rstrip(".")
    domain = domain.lower().rstrip(".")
    return host == domain or host.endswith("." + domain)


def _is_search_host(host):
    host = (host or "").lower().rstrip(".")
    if _is_domain_or_subdomain(host, "google.com"):
        return True
    return any(host == domain or host.endswith("." + domain) for domain in ENGINE_DOMAINS)


def _is_non_public_ip_literal(host):
    """Reject private/reserved IP literals without doing extra DNS lookups."""
    try:
        address = ipaddress.ip_address((host or "").strip("[]"))
    except ValueError:
        return False
    return not address.is_global


def _is_usable_source_url(url):
    """Validate URL syntax without resolving DNS or making a network request."""
    try:
        parsed = urlparse(url)
        if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
            return False
        if parsed.username is not None or parsed.password is not None:
            return False
        # Accessing .port validates numeric syntax and the 0..65535 range.
        port = parsed.port
        if port is not None and not 1 <= port <= 65535:
            return False
        host = parsed.hostname
        if any(ord(char) <= 32 or ord(char) == 127 for char in url) or "\\" in url:
            return False
        return True
    except (TypeError, ValueError):
        # urlparse raises ValueError for malformed bracketed IPv6 and ports.
        return False


def _clean(value):
    return re.sub(r"\s+", " ", unescape(value or "")).strip()


class _Anchors(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items, self.href, self.classes, self.text, self.skip = [], None, "", [], 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("script", "style", "noscript", "svg"):
            self.skip += 1
        if tag == "a" and self.href is None:
            self.href = attrs.get("href", "")
            self.classes = attrs.get("class", "")
            self.text = []

    def handle_data(self, data):
        if self.href is not None and not self.skip:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg") and self.skip:
            self.skip -= 1
        if tag == "a" and self.href is not None:
            self.items.append((self.href, _clean(" ".join(self.text)), self.classes.lower()))
            self.href, self.classes, self.text = None, "", []


class HTMLSearchProvider:
    name = "base"
    base_url = ""

    def build_url(self, query, limit):
        raise NotImplementedError

    def accept(self, href, title, classes):
        return bool(title and len(title) >= 5)

    def search(self, query, limit=10):
        url = self.build_url(query, limit)
        request = Request(url, headers={
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.8",
        })
        with urlopen(request, timeout=9) as response:
            body = response.read(1_500_000).decode(
                response.headers.get_content_charset() or "utf-8", errors="replace")
        low = body[:100_000].lower()
        if any(marker in low for marker in (
            "unusual traffic", "captcha", "verify you are human",
            "automated queries", "our systems have detected", "access denied",
        )):
            raise RuntimeError("provider returned a traffic-verification page")
        parser = _Anchors()
        parser.feed(body)
        found, seen = [], set()
        for href, title, classes in parser.items:
            if not self.accept(href, title, classes):
                continue
            try:
                absolute = urljoin(self.base_url, href)
            except ValueError:
                continue
            if not _is_usable_source_url(absolute):
                continue
            parsed = urlparse(absolute)
            # Unwrap common provider redirect wrappers before validating source URLs.
            if _is_domain_or_subdomain(parsed.hostname, "google.com") and parsed.path == "/url":
                absolute = (parse_qs(parsed.query).get("q") or parse_qs(parsed.query).get("url") or [""])[0]
            elif _is_domain_or_subdomain(parsed.hostname, "duckduckgo.com") and parsed.path.startswith("/l/"):
                absolute = (parse_qs(parsed.query).get("uddg") or [""])[0]
            if not _is_usable_source_url(absolute):
                continue
            parsed = urlparse(absolute)
            host = (parsed.hostname or "").lower().rstrip(".")
            if not host or _is_search_host(host):
                continue
            if host == "localhost" or host.endswith((".local", ".internal")):
                continue
            if _is_non_public_ip_literal(host):
                continue
            absolute = parsed._replace(fragment="").geturl()
            if absolute in seen:
                continue
            seen.add(absolute)
            domain = host[4:] if host.startswith("www.") else host
            found.append(SearchResult(title[:240], absolute, domain,
                                      provider=self.name, provider_rank=len(found) + 1))
            if len(found) >= limit:
                break
        if not found:
            raise RuntimeError("no usable result links parsed; provider markup may have changed")
        return found


class GoogleProvider(HTMLSearchProvider):
    name = "google"
    base_url = "https://www.google.com"

    def build_url(self, query, limit):
        return self.base_url + "/search?" + urlencode({"q": query, "num": limit, "hl": "en", "gbv": "1"})

    def accept(self, href, title, classes):
        return bool(title and len(title) >= 5 and (href.startswith("http") or href.startswith("/url?")))


class BingProvider(HTMLSearchProvider):
    name = "bing"
    base_url = "https://www.bing.com"

    def build_url(self, query, limit):
        return self.base_url + "/search?" + urlencode({"q": query, "count": limit, "setlang": "en-US"})

    def accept(self, href, title, classes):
        return bool(title and len(title) >= 5 and ("b_algo" in classes or href.startswith("http")))


class DuckDuckGoProvider(HTMLSearchProvider):
    name = "duckduckgo"
    base_url = "https://html.duckduckgo.com"

    def build_url(self, query, limit):
        return self.base_url + "/html/?" + urlencode({"q": query})

    def accept(self, href, title, classes):
        return bool(title and len(title) >= 5 and ("result__a" in classes or "result__url" in classes))


class BraveProvider(HTMLSearchProvider):
    name = "brave"
    base_url = "https://search.brave.com"

    def build_url(self, query, limit):
        return self.base_url + "/search?" + urlencode({"q": query, "source": "web"})

    def accept(self, href, title, classes):
        return bool(title and len(title) >= 5 and href.startswith("http"))


def default_providers():
    # Google is queried first in the priority tie-break; all providers are
    # still retrieved concurrently so fallback coverage is available.
    return [GoogleProvider(), BingProvider(), DuckDuckGoProvider(), BraveProvider()]
