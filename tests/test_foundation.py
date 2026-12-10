import unittest
from providers.base import SearchResult
from providers.html_adapters import GoogleProvider, BingProvider, DuckDuckGoProvider, BraveProvider
from core.dedup import deduplicate, canonical_url
from core.ranking import relevance
from core.search_manager import SearchManager
from urllib.error import HTTPError
from io import BytesIO


class FakeProvider:
    def __init__(self, name, results=None, error=None):
        self.name, self.results, self.error = name, results or [], error
    def search(self, query, limit=10):
        if self.error:
            raise RuntimeError(self.error)
        return self.results[:limit]


class FoundationTests(unittest.TestCase):
    def test_all_provider_adapters_build_search_urls(self):
        providers = [GoogleProvider(), BingProvider(), DuckDuckGoProvider(), BraveProvider()]
        for provider in providers:
            url = provider.build_url("PowerShell for loop", 10)
            self.assertIn("https://", url)
            self.assertIn("PowerShell", url)

    def test_canonical_url_removes_tracking(self):
        self.assertEqual(canonical_url("https://www.example.com/a/?utm_source=x&id=4#top"),
                         "https://example.com/a?id=4")

    def test_canonical_url_rejects_credentials_and_non_http(self):
        self.assertEqual(canonical_url("https://user:pass@example.com/a"), "")
        self.assertEqual(canonical_url("javascript:alert(1)"), "")

    def test_deduplicate_same_page_from_two_providers(self):
        a = SearchResult("PowerShell for statement", "https://www.example.com/a?utm_source=g", "example.com", provider="google")
        b = SearchResult("PowerShell for statement", "https://example.com/a", "example.com", provider="bing")
        self.assertEqual(len(deduplicate([a, b])), 1)

    def test_same_title_on_different_hosts_is_not_deduplicated(self):
        a = SearchResult("Getting started", "https://one.example/guide", "one.example")
        b = SearchResult("Getting started", "https://two.example/guide", "two.example")
        self.assertEqual(len(deduplicate([a, b])), 2)

    def test_relevance_prefers_exact_title_match(self):
        exact = relevance("PowerShell for loop", "PowerShell for loop examples", "Syntax and examples")
        weak = relevance("PowerShell for loop", "Dictionary of programming terms", "A glossary")
        self.assertGreater(exact, weak)

    def test_provider_warning_does_not_echo_query_or_request_url(self):
        secret = "private search phrase"
        provider = FakeProvider("leaky", error="failed https://search.example/?q=" + secret)
        manager = SearchManager([provider], retries=0)
        results, warnings = manager.search(secret)
        self.assertEqual(results, [])
        self.assertTrue(warnings)
        self.assertNotIn(secret, str(warnings))
        self.assertNotIn("search.example", str(warnings))

    def test_http_provider_warning_reports_status_without_url(self):
        class HttpProvider:
            name = "http429"
            def search(self, query, limit=10):
                raise HTTPError("https://search.example/?q=" + query, 429,
                                "Too Many Requests", {}, BytesIO())
        secret = "private query phrase"
        manager = SearchManager([HttpProvider()], retries=0)
        results, warnings = manager.search(secret)
        self.assertEqual(results, [])
        self.assertTrue(any("HTTP response status 429" in item for item in warnings))
        self.assertNotIn(secret, str(warnings))
        self.assertNotIn("search.example", str(warnings))

    def test_search_manager_aggregates_and_reports_failures(self):
        good = SearchResult("PowerShell for loop", "https://docs.example/powershell-loop", "docs.example", provider="fixture")
        manager = SearchManager([FakeProvider("fixture", [good]), FakeProvider("offline", error="blocked")], retries=0)
        results, warnings = manager.search("PowerShell for loop")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].provider, "fixture")
        self.assertTrue(any("offline" in warning for warning in warnings))


if __name__ == "__main__":
    unittest.main()
