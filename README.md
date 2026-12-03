# ChronoSeek 3.0

**Lightweight multi-provider web search with local query intelligence and source-first results.**

ChronoSeek retrieves public search pages, normalises and deduplicates results, ranks them locally with field-weighted BM25 and exact-match signals, and extracts passages or code from the original pages. It is designed for Android Termux and desktop Linux with Python's standard library only.

<p align="center">
  <img src="assets/chronoseek-preview.svg" alt="Animated concept preview of the ChronoSeek search interface" width="100%" />
</p>
<p align="center"><sub>Animated interface concept — illustrative only, not live search data.</sub></p>

## 1. Installation

### Android (Termux)

Install Termux from F-Droid or the official Termux GitHub releases, open it, then run:

```sh
pkg update && pkg upgrade
pkg install python git
```

Clone ChronoSeek and enter the project directory:

```sh
git clone https://github.com/chrono200/Chronoseek.git
cd Chronoseek
```

Start the application:

```sh
python server.py
```

Keep Termux running and open this address in your Android browser:

```text
http://127.0.0.1:8787
```

### Linux

Use Python 3.9 or newer, then run:

```sh
git clone https://github.com/chrono200/Chronoseek.git
cd Chronoseek
python3 server.py
```

Open `http://127.0.0.1:8787` in your browser.

### Dependencies

- Python 3.9+
- Internet access for web searches and source-page retrieval
- Python standard library only
- No `pip install`, root access, paid API key or remote AI service is required

## 2. Usage

1. Start the server with `python server.py` (or `python3 server.py` on Linux).
2. Open `http://127.0.0.1:8787`.
3. Enter a query and press **Search**.
4. Select a mode if you want to guide local extraction:
   - **Auto** — infer a basic mode from the query.
   - **How to** — favour steps and procedural passages.
   - **Code** — favour code-related source pages and extracted examples.
   - **Facts** — favour matching factual passages.
   - **Compare** — try to separate source passages for both sides.
5. Open the original source links to verify context and details.

Stop the server with `Ctrl+C` in Termux or the terminal.

### Change the port

The default address is `127.0.0.1:8787`. To use another port:

```sh
PORT=9000 python server.py
```

Then open `http://127.0.0.1:9000`.

### Health check

With the server running:

```sh
curl http://127.0.0.1:8787/api/health
```

The response reports the application version and confirms that remote AI is not used.

### Search API

The browser uses the same local endpoint. You can call it directly:

```sh
curl -X POST http://127.0.0.1:8787/api/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"Python list comprehensions","mode":"auto"}'
```

The JSON response includes the query intent, extracted notes (when source material supports them), original source URLs, provider information and provider warnings. If no sufficiently relevant source results are found, ChronoSeek returns an error instead of inventing results.

## 3. Check live provider availability

To test whether the public HTML search pages are reachable from your current network, run:

```sh
python scripts/provider_check.py "Python Termux installation"
```

The diagnostic sends **one search request per configured provider**, concurrently, with no retry and no source-page extraction. It prints JSON with each provider's status, elapsed time, result count and up to three result domains. It does not print the query itself. Use a non-sensitive test query: the search providers will receive it as part of the request.

A provider marked `ok` returned parseable result links during this single check. That does not guarantee future availability or prove that every returned page is useful. `empty` means the request completed but no supported result links were parsed. `error` can indicate a network failure, rate limit, block, challenge page or changed provider markup. Run the diagnostic sparingly; repeated checks may trigger provider protections.

## 4. Run the tests

From the project directory:

```sh
python -m unittest discover -s tests -v
```

The test suite is offline and uses fixtures/fake providers. It checks provider URL construction, query intent, sparse-result expansion, ranking, URL canonicalisation, deduplication, page extraction and failure handling. Passing offline tests does **not** certify that a live search provider is reachable.

## 5. How search works

```text
Original query
    ↓
Local intent detection
    ↓
Google / Bing / DuckDuckGo / Brave retrieval
    ↓
Sparse-result check → one deterministic fallback query if needed
    ↓
Normalisation and deduplication
    ↓
Local BM25 + exact-match ranking
    ↓
Safe source-page retrieval and text extraction
    ↓
Original source links + extracted passages
```

- The original query is always attempted first.
- Query intent and at most one fallback expansion are computed locally with deterministic rules; no remote model receives the query for relevance scoring.
- Expansion is only attempted when the first pass yields too few relevant unique pages, limiting extra network traffic.
- BM25 ranking, exact-match boosts, filtering, deduplication and page extraction run locally.
- ChronoSeek does not use generative AI to compose search answers. Any notes, steps or code shown are extracted and selected from fetched source pages.
- Chrono Builder is intentionally separate and is not part of ordinary search.

## 6. Provider and network limitations

The current adapters use public HTML search pages rather than official provider APIs. Google is preferred by ordering, but it may block automated requests, return consent/challenge pages or change its markup. Bing, DuckDuckGo and Brave may also rate-limit, block or change their pages. Availability depends on provider policy, network, region and time; this repository does not claim that every provider is live or reliable on every connection.

Search providers receive the query when ChronoSeek requests search results from them. Local processing means the query is not sent to a remote AI service; it does **not** hide the query from the selected search providers.

ChronoSeek rejects unsupported or non-public destination URLs before fetching source pages. Extracted passages are heuristic excerpts, not a substitute for reading the original page. Always verify important or time-sensitive information at its source.

- Source-page requests validate public destinations and re-check redirect targets; HTTPS-to-HTTP redirects are rejected. This reduces unsafe redirects, but standard-library DNS validation cannot completely eliminate DNS-rebinding races.
- Only HTML/XHTML pages are parsed. Other content types fall back to the provider search snippet. Page downloads are size-limited, and hidden, navigation, script, template and other non-content regions are skipped.
- Displayed excerpts and extractive notes require meaningful whole-token overlap with the original query. When a fetched page contains no sufficiently matching passage, ChronoSeek leaves the answer empty rather than filling it with unrelated text.

## 7. Troubleshooting

**Port already in use**

```sh
PORT=9000 python server.py
```

**No useful results**

Try a more specific query or search again later. One or more providers may be blocking automated access or serving changed HTML. ChronoSeek intentionally prefers an empty result set over unrelated filler.

**The page does not open**

Confirm the server is still running and use the exact local address printed in the terminal. If you changed `PORT`, use that port in the browser URL.

---

**ChronoSeek** · A Chronodisrup project.
