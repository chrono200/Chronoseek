"""Concurrent provider retrieval with bounded retries and sparse-result fallback."""
from concurrent.futures import ThreadPoolExecutor, as_completed
import socket
import time
from urllib.error import HTTPError, URLError

from providers.html_adapters import default_providers
from core.query import build_query_plan
from core.ranking import rank_results
from core.dedup import deduplicate


def _safe_provider_error(exc):
    """Return a bounded diagnostic without leaking request URLs or query text."""
    if isinstance(exc, HTTPError):
        return "HTTP response status {}".format(exc.code)
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "request timed out"
    if isinstance(exc, URLError):
        return "provider connection failed"
    if isinstance(exc, (ConnectionError, OSError)):
        return "network or connection failure"
    return "provider request failed ({})".format(type(exc).__name__)


class SearchManager:
    def __init__(self, providers=None, workers=4, retries=1, expansion_threshold=4):
        self.providers = providers or default_providers()
        self.workers = max(1, min(int(workers), 4))
        self.retries = max(0, min(int(retries), 2))
        self.expansion_threshold = max(1, min(int(expansion_threshold), 8))

    def _run_provider(self, provider, query, limit):
        last_error = None
        for attempt in range(self.retries + 1):
            try:
                return provider.name, provider.search(query, limit), None
            except Exception as exc:
                last_error = _safe_provider_error(exc)
                if attempt < self.retries:
                    time.sleep(0.25 * (attempt + 1))
        return provider.name, [], last_error or "provider failed"

    def _retrieve(self, query, limit):
        results, warnings = [], []
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            futures = [pool.submit(self._run_provider, p, query, limit) for p in self.providers]
            for future in as_completed(futures):
                name, items, error = future.result()
                if error:
                    warnings.append(name + ": " + error)
                results.extend(items)
        return results, warnings

    def search(self, query, limit=10):
        limit = max(1, min(int(limit), 30))
        plan = build_query_plan(query)
        results, warnings = self._retrieve(plan.primary, limit)

        # Rank before URL deduplication so provider preference breaks ties for
        # duplicate links consistently, regardless of network completion order.
        primary_ranked = rank_results(plan.original, results)
        unique = deduplicate(primary_ranked)
        primary_ranked = rank_results(plan.original, unique)
        useful = sum(1 for item in primary_ranked if item.relevance >= 3.0)

        # Expansion is a bounded second pass, only when the first pass has too
        # few relevant unique pages. This avoids doubling healthy searches.
        if useful < min(self.expansion_threshold, limit) and plan.fallbacks and (unique or not warnings):
            expanded, expanded_warnings = self._retrieve(plan.fallbacks[0], limit)
            results.extend(expanded)
            warnings.extend("expanded query: " + item for item in expanded_warnings)
            warnings.append("deterministic query expansion used (" + plan.intent + ")")

        ranked = rank_results(plan.original, results)
        unique = deduplicate(ranked)
        ranked = rank_results(plan.original, unique)
        return ranked[:limit], warnings
