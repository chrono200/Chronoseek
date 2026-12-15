import unittest
from unittest.mock import patch

from providers.html_adapters import (
    GoogleProvider, BingProvider, DuckDuckGoProvider, BraveProvider,
)


class FakeHeaders:
    def get_content_charset(self):
        return "utf-8"


class FakeResponse:
    def __init__(self, body):
        self.body = body.encode("utf-8")
        self.headers = FakeHeaders()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, limit):
        return self.body[:limit]


class ProviderFixtureTests(unittest.TestCase):
    def test_adapters_parse_provider_shaped_external_result_links(self):
        cases = [
            (GoogleProvider(), '<a href="https://docs.example.org/python">Python documentation guide</a>'),
            (BingProvider(), '<li class="b_algo"><a href="https://docs.example.org/python">Python documentation guide</a></li>'),
            (DuckDuckGoProvider(), '<a class="result__a" href="https://docs.example.org/python">Python documentation guide</a>'),
            (BraveProvider(), '<a href="https://docs.example.org/python">Python documentation guide</a>'),
        ]
        for provider, anchor in cases:
            with self.subTest(provider=provider.name):
                html = '<html><body>' + anchor + '</body></html>'
                with patch("providers.html_adapters.urlopen", return_value=FakeResponse(html)):
                    results = provider.search("Python documentation", limit=5)
                self.assertEqual(len(results), 1)
                self.assertEqual(results[0].url, "https://docs.example.org/python")
                self.assertEqual(results[0].provider, provider.name)

    def test_duckduckgo_redirect_is_unwrapped_to_original_source(self):
        html = ('<a class="result__a" href="https://duckduckgo.com/l/?uddg='
                'https%3A%2F%2Fdocs.example.org%2Fpython">Python documentation guide</a>')
        with patch("providers.html_adapters.urlopen", return_value=FakeResponse(html)):
            results = DuckDuckGoProvider().search("Python documentation", limit=5)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].url, "https://docs.example.org/python")

    def test_domain_substrings_are_not_mistaken_for_search_engines(self):
        html = '<a href="https://notgoogle.com/article">Python documentation guide</a>'
        with patch("providers.html_adapters.urlopen", return_value=FakeResponse(html)):
            results = GoogleProvider().search("Python documentation", limit=5)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].domain, "notgoogle.com")

    def test_google_prefix_lookalike_is_not_filtered_as_search_host(self):
        html = '<a href="https://google.evil.com/article">Python documentation guide</a>'
        with patch("providers.html_adapters.urlopen", return_value=FakeResponse(html)):
            results = GoogleProvider().search("Python documentation", limit=5)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].url, "https://google.evil.com/article")
        self.assertEqual(results[0].domain, "google.evil.com")

    def test_google_lookalike_host_is_not_unwrapped_as_google(self):
        target = "https://evilgoogle.com/url?q=https%3A%2F%2Fdocs.example.org%2Fpython"
        html = '<a href="' + target + '">Python documentation guide</a>'
        with patch("providers.html_adapters.urlopen", return_value=FakeResponse(html)):
            results = GoogleProvider().search("Python documentation", limit=5)
        self.assertEqual(results[0].url, target)
        self.assertEqual(results[0].domain, "evilgoogle.com")

    def test_duckduckgo_lookalike_host_is_not_unwrapped_as_duckduckgo(self):
        target = ("https://evilduckduckgo.com/l/?uddg="
                  "https%3A%2F%2Fdocs.example.org%2Fpython")
        html = '<a class="result__a" href="' + target + '">Python documentation guide</a>'
        with patch("providers.html_adapters.urlopen", return_value=FakeResponse(html)):
            results = DuckDuckGoProvider().search("Python documentation", limit=5)
        self.assertEqual(results[0].url, target)
        self.assertEqual(results[0].domain, "evilduckduckgo.com")

    def test_credential_bearing_source_urls_are_rejected(self):
        html = '<a href="https://user:password@docs.example.org/python">Python documentation guide</a>'
        with patch("providers.html_adapters.urlopen", return_value=FakeResponse(html)):
            with self.assertRaisesRegex(RuntimeError, "no usable result"):
                GoogleProvider().search("Python documentation", limit=5)

    def test_malformed_ports_and_authorities_are_rejected(self):
        urls = (
            "https://docs.example.org:abc/python",
            "https://docs.example.org:99999/python",
            "https://[2001:db8::1/python",
            "https://docs.example.org\\\\evil.example/path",
        )
        for url in urls:
            with self.subTest(url=url):
                html = '<a href="' + url + '">Python documentation guide</a>'
                with patch("providers.html_adapters.urlopen", return_value=FakeResponse(html)):
                    with self.assertRaisesRegex(RuntimeError, "no usable result"):
                        GoogleProvider().search("Python documentation", limit=5)

    def test_private_and_reserved_ip_literal_sources_are_rejected(self):
        urls = (
            "http://127.0.0.1/admin",
            "http://10.0.0.8/private",
            "http://192.168.1.20/router",
            "http://[::1]/private",
            "http://[fc00::1]/private",
        )
        for url in urls:
            with self.subTest(url=url):
                html = '<a href="' + url + '">Python documentation guide</a>'
                with patch("providers.html_adapters.urlopen", return_value=FakeResponse(html)):
                    with self.assertRaisesRegex(RuntimeError, "no usable result"):
                        GoogleProvider().search("Python documentation", limit=5)

    def test_google_redirect_is_unwrapped_to_original_source(self):
        html = ('<a href="https://www.google.com/url?q='
                'https%3A%2F%2Fdocs.example.org%2Fpython&sa=U">'
                'Python documentation guide</a>')
        with patch("providers.html_adapters.urlopen", return_value=FakeResponse(html)):
            results = GoogleProvider().search("Python documentation", limit=5)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].url, "https://docs.example.org/python")
        self.assertNotIn("google.com/url", results[0].url)

    def test_challenge_page_is_reported_as_provider_failure(self):
        html = "<html><body>Unusual traffic detected. Verify you are human.</body></html>"
        with patch("providers.html_adapters.urlopen", return_value=FakeResponse(html)):
            with self.assertRaisesRegex(RuntimeError, "verification"):
                GoogleProvider().search("test query")


if __name__ == "__main__":
    unittest.main()
