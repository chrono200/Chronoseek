import unittest

from core.dedup import canonical_url


class CanonicalURLTests(unittest.TestCase):
    def test_tracking_parameters_and_fragments_are_removed(self):
        self.assertEqual(
            canonical_url("https://www.example.org/article?utm_source=google&id=7#part"),
            "https://example.org/article?id=7",
        )

    def test_meaningful_query_parameters_are_preserved(self):
        self.assertEqual(
            canonical_url("https://example.org/search?q=python&page=2"),
            "https://example.org/search?page=2&q=python",
        )

    def test_default_ports_are_normalized(self):
        self.assertEqual(canonical_url("https://example.org:443/docs"), "https://example.org/docs")
        self.assertEqual(canonical_url("http://example.org:80/docs"), "http://example.org/docs")

    def test_zero_and_out_of_range_ports_are_rejected(self):
        for url in ("https://example.org:0/docs", "https://example.org:65536/docs"):
            with self.subTest(url=url):
                self.assertEqual(canonical_url(url), "")

    def test_malformed_ports_and_authorities_are_rejected(self):
        for url in ("https://example.org:abc/docs", "https://[::1/docs", "https://example.org\\evil.test/"):
            with self.subTest(url=url):
                self.assertEqual(canonical_url(url), "")

    def test_non_http_schemes_are_rejected(self):
        self.assertEqual(canonical_url("file:///etc/passwd"), "")


if __name__ == "__main__":
    unittest.main()
