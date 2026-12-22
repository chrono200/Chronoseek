import unittest

from unittest.mock import patch
from urllib.request import Request

from server import (
    PageTextParser, SafeRedirectHandler, fetch, make_answer, read_page, safe_public_url,
    relevant_blocks, required_passage_matches,
)


class ExtractionTests(unittest.TestCase):
    def test_page_parser_skips_navigation_and_extracts_code(self):
        source = '''<html><head><title>Example</title></head><body>
        <nav>Home About Contact</nav><main><h1>Python example</h1>
        <p>This paragraph contains useful information about Python loops and their behaviour.</p>
        <pre><code>for item in items:\n    print(item)</code></pre></main>
        <footer>Privacy policy subscribe</footer></body></html>'''
        parser = PageTextParser()
        parser.feed(source)
        text = " ".join(parser.parts)
        self.assertIn("Python example", text)
        self.assertNotIn("Privacy policy", text)
        self.assertNotIn("Home About Contact", text)
        self.assertTrue(any("for item in items" in code for code in parser.codes))

    def test_no_source_documents_means_no_answer(self):
        self.assertIsNone(make_answer("summary", "some query", []))
        self.assertIsNone(make_answer("code", "Python for loop", []))


    def test_source_fetch_guard_rejects_local_and_non_http_urls(self):
        self.assertFalse(safe_public_url("http://127.0.0.1:8787/"))
        self.assertFalse(safe_public_url("http://localhost/"))
        self.assertFalse(safe_public_url("file:///etc/passwd"))


    def test_hidden_and_template_content_is_not_extracted(self):
        source = '''<main>
        <p>Visible Python documentation paragraph with useful details.</p>
        <div hidden>Hidden secret token</div>
        <div aria-hidden="true">Screen-reader-hidden content</div>
        <div style="display:none">Invisible injected text</div>
        <template>Template placeholder text</template>
        </main>'''
        parser = PageTextParser()
        parser.feed(source)
        extracted = ' '.join(parser.parts)
        self.assertIn('Visible Python documentation', extracted)
        for forbidden in ('Hidden secret', 'Screen-reader-hidden', 'Invisible injected', 'Template placeholder'):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, extracted)

    def test_irrelevant_page_text_does_not_produce_an_answer(self):
        docs = [{
            "title": "Python installation reference",
            "domain": "docs.example",
            "text": "The weather forecast predicts rain across the coastal region. "
                    "Temperatures should remain mild throughout the weekend.",
            "snippets": [],
        }]
        self.assertIsNone(make_answer("summary", "Python Termux installation", docs))

    def test_multi_term_query_rejects_single_keyword_false_positive(self):
        query = "Python Termux installation"
        self.assertEqual(required_passage_matches(query), 2)
        text = (
            "Python is a popular programming language used worldwide. "
            "Termux is a useful Android terminal environment."
        )
        self.assertEqual(relevant_blocks(query, text), [])

    def test_multi_term_query_keeps_only_passages_with_minimum_coverage(self):
        query = "Python Termux installation"
        text = (
            "Python is a popular programming language used worldwide. "
            "Termux installation lets users install Python packages on Android."
        )
        blocks = relevant_blocks(query, text)
        self.assertEqual(len(blocks), 1)
        self.assertIn("Termux installation", blocks[0])

    def test_summary_uses_matching_passages_only(self):
        docs = [{
            "title": "Python list guide",
            "domain": "docs.example",
            "text": "Python list comprehensions create a list from an iterable. "
                    "The coastal weather forecast predicts rain tomorrow.",
            "snippets": [],
        }]
        answer = make_answer("summary", "Python list comprehensions", docs)
        self.assertIsNotNone(answer)
        self.assertIn("Python list comprehensions", answer["text"])
        self.assertNotIn("coastal weather", answer["text"])

    def test_redirect_to_private_destination_is_blocked(self):
        handler = SafeRedirectHandler()
        request = Request("https://public.example/start")
        with patch("server.safe_public_url", return_value=False):
            with self.assertRaisesRegex(ValueError, "redirect"):
                handler.redirect_request(request, None, 302, "Found", {}, "http://127.0.0.1/admin")

    def test_https_redirect_downgrade_is_blocked(self):
        handler = SafeRedirectHandler()
        request = Request("https://public.example/start")
        with patch("server.safe_public_url", return_value=True):
            with self.assertRaisesRegex(ValueError, "HTTPS-to-HTTP"):
                handler.redirect_request(request, None, 302, "Found", {}, "http://public.example/final")

    def test_source_fetch_rejects_oversized_response_instead_of_silently_truncating(self):
        class Headers:
            def get_content_charset(self):
                return "utf-8"
            def get(self, key, default=None):
                return "text/html" if key == "Content-Type" else default
        class Response:
            headers = Headers()
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def geturl(self):
                return "https://public.example/page"
            def read(self, limit):
                return b"12345"[:limit]
        with patch("server.safe_public_url", return_value=True), \
             patch("server.SAFE_OPENER.open", return_value=Response()):
            with self.assertRaisesRegex(ValueError, "size limit"):
                fetch("https://public.example/page", limit=4)

    def test_non_html_source_keeps_provider_snippet_out_of_page_text(self):
        item = {
            "title": "Python reference",
            "url": "https://docs.example/reference.pdf",
            "domain": "docs.example",
            "snippet": "Python reference snippet from the search provider.",
        }
        with patch("server.safe_public_url", return_value=True), \
             patch("server.fetch", return_value=("%PDF-1.7 binary data", "application/pdf")):
            result = read_page(item, "Python reference")
        self.assertEqual(result["text"], "")
        self.assertEqual(result["snippet"], item["snippet"])
        self.assertEqual(result["excerpt"], "")
        self.assertEqual(result["snippets"], [])
        self.assertIsNone(make_answer("summary", "Python reference", [result]))

    def test_failed_source_fetch_keeps_snippet_as_metadata_only(self):
        item = {
            "title": "Python reference",
            "url": "https://docs.example/reference",
            "domain": "docs.example",
            "snippet": "Python reference snippet from the search provider.",
        }
        with patch("server.safe_public_url", return_value=True), \
             patch("server.fetch", side_effect=OSError("connection failed")):
            result = read_page(item, "Python reference")
        self.assertEqual(result["text"], "")
        self.assertEqual(result["snippet"], item["snippet"])
        self.assertIsNone(make_answer("summary", "Python reference", [result]))

    def test_safe_public_url_rejects_embedded_credentials_without_dns_lookup(self):
        self.assertFalse(safe_public_url("https://user:password@example.com/page"))

    def test_mixed_public_and_private_dns_answers_are_rejected(self):
        public = ("", [], [], "", ("93.184.216.34", 0))
        private = ("", [], [], "", ("10.0.0.8", 0))
        with patch("server.socket.getaddrinfo", return_value=[public, private]):
            self.assertFalse(safe_public_url("https://mixed.example/page"))

    def test_html_markup_served_as_plain_text_is_not_parsed(self):
        item = {
            "title": "Python reference",
            "url": "https://docs.example/reference.txt",
            "domain": "docs.example",
            "snippet": "Python reference snippet from the search provider.",
        }
        with patch("server.safe_public_url", return_value=True), \
             patch("server.fetch", return_value=("<html><body>Python reference content</body></html>", "text/plain")):
            result = read_page(item, "Python reference")
        self.assertEqual(result["text"], "")
        self.assertEqual(result["snippet"], item["snippet"])
        self.assertEqual(result["excerpt"], "")

    def test_extracted_answer_is_source_derived(self):
        docs = [{
            "title": "Python loops",
            "domain": "docs.example",
            "text": "Python loops repeat a block of code for each item in a sequence. "
                    "The loop variable receives each item before the body executes.",
            "snippets": [],
        }]
        answer = make_answer("summary", "Python loops", docs)
        self.assertIsNotNone(answer)
        self.assertEqual(answer["kind"], "text")
        self.assertIn("Python loops repeat", answer["text"])


    def test_source_fetch_guard_rejects_explicit_zero_port(self):
        self.assertFalse(safe_public_url("https://example.com:0/page"))

    def test_source_fetch_guard_rejects_out_of_range_port(self):
        self.assertFalse(safe_public_url("https://example.com:65536/page"))


if __name__ == "__main__":
    unittest.main()
