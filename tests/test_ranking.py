import unittest

from core.ranking import rank_results, tokens
from providers.base import SearchResult


def item(title, url, snippet="", provider="unknown"):
    from urllib.parse import urlparse
    return SearchResult(title, url, urlparse(url).hostname or "", snippet=snippet, provider=provider)


class BM25RankingTests(unittest.TestCase):
    def test_exact_title_phrase_beats_keyword_reordering(self):
        exact = item("Python list comprehension examples", "https://docs.example/python-list")
        loose = item("Examples and notes about Python lists", "https://blog.example/lists")
        ranked = rank_results("Python list comprehension", [loose, exact])
        self.assertIs(ranked[0], exact)
        self.assertGreater(exact.relevance, loose.relevance)

    def test_no_substring_false_positive(self):
        unrelated = item("Education domain overview", "https://example.org/education")
        matching = item("Cat nutrition guide", "https://example.org/cat-care")
        ranked = rank_results("cat", [unrelated, matching])
        self.assertIs(ranked[0], matching)
        self.assertLess(unrelated.relevance, matching.relevance)

    def test_google_wins_equal_relevance_tie(self):
        bing = item("Python list comprehension guide", "https://docs.example/python-list", provider="bing")
        google = item("Python list comprehension guide", "https://docs.example/python-list", provider="google")
        ranked = rank_results("Python list comprehension", [bing, google])
        self.assertIs(ranked[0], google)

    def test_technical_tokens_are_preserved(self):
        for value in ("c", "r", "c++", "c#", ".net", "node.js"):
            with self.subTest(value=value):
                self.assertIn(value, tokens(value))

    def test_relevant_concise_document_beats_long_keyword_stuffing(self):
        concise = item("Rust ownership guide", "https://docs.example/rust-ownership",
                       "Ownership rules explain moves and borrowing in Rust.")
        noisy = item("General programming notes", "https://blog.example/misc",
                     ("Rust is mentioned here. " * 80) + "Ownership appears once.")
        ranked = rank_results("Rust ownership", [noisy, concise])
        self.assertIs(ranked[0], concise)


if __name__ == "__main__":
    unittest.main()
