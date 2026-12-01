import unittest

from server import PageTextParser, make_answer, safe_public_url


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


if __name__ == "__main__":
    unittest.main()
