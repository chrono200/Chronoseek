import unittest

from core.query import build_query_plan, detect_intent
from core.search_manager import SearchManager
from providers.base import SearchResult


class RecordingProvider:
    def __init__(self, name, primary_results=None, fallback_results=None):
        self.name = name
        self.primary_results = primary_results or []
        self.fallback_results = fallback_results or []
        self.queries = []

    def search(self, query, limit=10):
        self.queries.append(query)
        items = self.primary_results if len(self.queries) == 1 else self.fallback_results
        return items[:limit]


def result(title, url, provider="fixture"):
    from urllib.parse import urlparse
    return SearchResult(title, url, urlparse(url).hostname or "", provider=provider)


class QueryPlanningTests(unittest.TestCase):
    def test_detects_common_intents(self):
        self.assertEqual(detect_intent("How do I install Python on Termux?"), "howto")
        self.assertEqual(detect_intent("Python traceback module not found"), "troubleshooting")
        self.assertEqual(detect_intent("Python vs Java"), "compare")
        self.assertEqual(detect_intent("What is BM25 ranking?"), "definition")
        self.assertEqual(detect_intent("Who is the president of France?"), "factual")

    def test_builds_one_deterministic_howto_fallback(self):
        plan = build_query_plan("How do I install Python on Termux?")
        self.assertEqual(plan.primary, "How do I install Python on Termux")
        self.assertEqual(plan.intent, "howto")
        self.assertEqual(plan.fallbacks, ("install Python on Termux tutorial",))

    def test_preserves_exact_and_advanced_queries(self):
        self.assertEqual(build_query_plan('"python list comprehension"').fallbacks, ())
        self.assertEqual(build_query_plan("site:docs.python.org list comprehension").fallbacks, ())
        self.assertEqual(build_query_plan("https://example.com/docs").fallbacks, ())

    def test_expansion_is_only_used_for_sparse_first_pass(self):
        p = RecordingProvider("fixture", [], [result("Install Python on Termux guide", "https://docs.example/install-python")])
        manager = SearchManager([p], retries=0, expansion_threshold=3)
        found, warnings = manager.search("How do I install Python on Termux?")
        self.assertEqual(len(p.queries), 2)
        self.assertEqual(p.queries[1], "install Python on Termux tutorial")
        self.assertEqual(len(found), 1)
        self.assertTrue(any("query expansion used" in warning for warning in warnings))

    def test_expansion_runs_when_initial_candidates_are_irrelevant(self):
        unrelated = [result("Weather forecast " + str(i), "https://weather.example/page-" + str(i)) for i in range(4)]
        fallback = [result("Install Python on Termux guide", "https://docs.example/termux-python")]
        p = RecordingProvider("fixture", unrelated, fallback)
        manager = SearchManager([p], retries=0, expansion_threshold=3)
        found, warnings = manager.search("How do I install Python on Termux?")
        self.assertEqual(len(p.queries), 2)
        self.assertTrue(any("query expansion used" in warning for warning in warnings))
        self.assertTrue(found)

    def test_all_providers_failed_does_not_spend_data_on_expansion(self):
        class OfflineProvider:
            name = "offline"
            def __init__(self):
                self.calls = 0
            def search(self, query, limit=10):
                self.calls += 1
                raise RuntimeError("blocked")
        provider = OfflineProvider()
        manager = SearchManager([provider], retries=0, expansion_threshold=3)
        found, warnings = manager.search("How do I install Python on Termux?")
        self.assertEqual(found, [])
        self.assertEqual(provider.calls, 1)
        self.assertTrue(any("provider request failed (RuntimeError)" in warning for warning in warnings))
        self.assertNotIn("blocked", str(warnings))

    def test_no_expansion_when_primary_has_enough_results(self):
        primary = [result("Install Python on Termux guide " + str(i), "https://docs.example/termux-python-" + str(i)) for i in range(4)]
        p = RecordingProvider("fixture", primary, [])
        manager = SearchManager([p], retries=0, expansion_threshold=3)
        manager.search("How do I install Python on Termux?")
        self.assertEqual(len(p.queries), 1)

    def test_google_duplicate_wins_provider_race(self):
        title = "Python list comprehension guide"
        url = "https://docs.example/python-list"
        bing = RecordingProvider("bing", [SearchResult(title, url, "docs.example", provider="bing", provider_rank=1)])
        google = RecordingProvider("google", [SearchResult(title, url, "docs.example", provider="google", provider_rank=1)])
        manager = SearchManager([bing, google], retries=0, expansion_threshold=1)
        found, _ = manager.search("Python list comprehension")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].provider, "google")


if __name__ == "__main__":
    unittest.main()
