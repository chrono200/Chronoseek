#!/usr/bin/env python3
"""One-pass live provider diagnostic for ChronoSeek.

Makes at most one request per configured provider. It does not retry, fetch
result pages, save queries, or send anything to a remote AI service.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import socket
import time
from urllib.error import HTTPError

from providers.html_adapters import default_providers


def _safe_error(exc):
    """Describe failure without echoing request URLs, queries, or response data."""
    if isinstance(exc, HTTPError):
        return "HTTP response status {}".format(exc.code)
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "request timed out"
    if isinstance(exc, (ConnectionError, OSError)):
        return "network or connection failure"
    return "request failed ({})".format(type(exc).__name__)


def check_provider(provider, query, limit=3):
    started = time.monotonic()
    try:
        results = provider.search(query, limit=limit)
        return {
            "provider": provider.name,
            "status": "ok" if results else "empty",
            "result_count": len(results),
            "sample_domains": list(dict.fromkeys(
                item.domain for item in results[:3] if item.domain
            )),
            "elapsed_ms": round((time.monotonic() - started) * 1000),
        }
    except Exception as exc:
        return {
            "provider": provider.name,
            "status": "error",
            "result_count": 0,
            "error": _safe_error(exc),
            "elapsed_ms": round((time.monotonic() - started) * 1000),
        }


def run_diagnostic(query, providers=None):
    providers = list(providers if providers is not None else default_providers())
    report = {
        "query_length": len(query),
        "request_policy": "one request per provider; no retries; no page extraction",
        "providers": [],
    }
    if not query.strip():
        raise ValueError("A non-empty search query is required.")

    # Bounded to four workers to match the mobile-friendly search pipeline.
    with ThreadPoolExecutor(max_workers=min(4, max(1, len(providers)))) as pool:
        futures = [pool.submit(check_provider, provider, query) for provider in providers]
        completed = {}
        for future in as_completed(futures):
            item = future.result()
            completed[item["provider"]] = item

    # Preserve configured provider order in the report.
    report["providers"] = [completed[p.name] for p in providers]
    report["summary"] = {
        "checked": len(providers),
        "working": sum(1 for item in report["providers"] if item["status"] == "ok"),
        "empty": sum(1 for item in report["providers"] if item["status"] == "empty"),
        "failed": sum(1 for item in report["providers"] if item["status"] == "error"),
    }
    return report


def main():
    parser = argparse.ArgumentParser(
        description="Check configured ChronoSeek search providers once each."
    )
    parser.add_argument("query", help="A short query to use for the live check")
    args = parser.parse_args()
    try:
        print(json.dumps(run_diagnostic(args.query), indent=2, ensure_ascii=False))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
