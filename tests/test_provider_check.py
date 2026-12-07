import unittest
from urllib.error import HTTPError
from io import BytesIO

from scripts.provider_check import check_provider, run_diagnostic


class FakeResult:
    def __init__(self, domain):
        self.domain = domain


class GoodProvider:
    name = "fixture-good"

    def search(self, query, limit=10):
        return [FakeResult("docs.example")]


class EmptyProvider:
    name = "fixture-empty"

    def search(self, query, limit=10):
        return []


class BrokenProvider:
    name = "fixture-broken"

    def search(self, query, limit=10):
        raise RuntimeError("fixture network failure")


class LeakyErrorProvider:
    name = "fixture-leaky"

    def search(self, query, limit=10):
        raise RuntimeError("request failed for https://search.example/?q=" + query)


class HttpErrorProvider:
    name = "fixture-http"

    def search(self, query, limit=10):
        raise HTTPError("https://search.example/?q=" + query, 429, "Too Many Requests", {}, BytesIO())


class ProviderDiagnosticTests(unittest.TestCase):
    def test_reports_success_empty_and_failure_separately(self):
        report = run_diagnostic(
            "example query",
            [GoodProvider(), EmptyProvider(), BrokenProvider()],
        )
        self.assertEqual(report["summary"], {
            "checked": 3, "working": 1, "empty": 1, "failed": 1,
        })
        self.assertEqual(
            [item["provider"] for item in report["providers"]],
            ["fixture-good", "fixture-empty", "fixture-broken"],
        )
        self.assertEqual(report["providers"][0]["sample_domains"], ["docs.example"])
        self.assertNotIn("query", report["providers"][0])

    def test_empty_query_is_rejected_before_network_calls(self):
        with self.assertRaisesRegex(ValueError, "non-empty"):
            run_diagnostic("   ", [GoodProvider()])

    def test_failure_does_not_echo_query_or_request_url(self):
        secret = "private test phrase"
        result = check_provider(LeakyErrorProvider(), secret)
        self.assertEqual(result["status"], "error")
        self.assertNotIn(secret, str(result))
        self.assertNotIn("search.example", str(result))

    def test_http_error_reports_status_without_echoing_url(self):
        secret = "sensitive search phrase"
        result = check_provider(HttpErrorProvider(), secret)
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error"], "HTTP response status 429")
        self.assertNotIn(secret, str(result))
        self.assertNotIn("search.example", str(result))


if __name__ == "__main__":
    unittest.main()
