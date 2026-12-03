"""Field-weighted BM25 ranking with deterministic exact-match signals."""
from collections import Counter
from math import log
import re

STOP = {
    "a", "an", "the", "and", "or", "but", "if", "then", "than", "to", "of",
    "in", "on", "at", "by", "as", "is", "are", "was", "were", "be", "been",
    "being", "for", "from", "with", "without", "into", "about", "over", "under",
    "how", "what", "when", "where", "which", "who", "why", "does", "do", "did",
    "can", "could", "should", "would", "please", "tell", "show", "give", "me",
    "my", "your", "you", "this", "that", "these", "those", "it", "its", "use", "using",
}
FIELD_WEIGHTS = {"title": 2.6, "snippet": 1.0, "url": 0.55}
K1 = 1.2
B = 0.72


def tokens(text):
    """Tokenize technical terms without substring matches (C++, C#, node.js)."""
    return [token for token in re.findall(r"[a-z0-9_+#.-]+", (text or "").lower())
            if (len(token) > 1 or token in {"c", "r"}) and token not in STOP]


def _phrase(text):
    return " ".join(tokens(text))


def _fields(item):
    url = getattr(item, "url", "") or ""
    # URL punctuation separates path words, while preserving technical suffixes.
    url_text = re.sub(r"https?://|[/?=&_%]", " ", url)
    return {
        "title": tokens(getattr(item, "title", "")),
        "snippet": tokens(getattr(item, "snippet", "")),
        "url": tokens(url_text.replace(".", " ").replace("-", " ")),
    }


def _sort_key(item):
    # Google is the preferred first-choice source when relevance is otherwise
    # equal; the provider's own rank is the next tie-breaker.
    provider_priority = getattr(item, "provider", "").lower() == "google"
    return (
        getattr(item, "relevance", 0.0),
        provider_priority,
        -getattr(item, "provider_rank", 0),
    )


def rank_results(query, results):
    """Assign BM25 scores using the current result set as its small corpus.

    The query and all ranking inputs stay on-device. Exact phrase and title
    coverage boosts help concise, directly matching pages outrank keyword soup.
    """
    query_terms = tokens(query)
    if not query_terms or not results:
        for item in results:
            item.relevance = 0.0
        return sorted(results, key=_sort_key, reverse=True)

    fields = [_fields(item) for item in results]
    effective_lengths = []
    term_frequencies = []
    document_terms = []
    for doc in fields:
        weighted = Counter()
        length = 0.0
        all_terms = set()
        for field, weight in FIELD_WEIGHTS.items():
            counts = Counter(doc[field])
            for term, count in counts.items():
                weighted[term] += count * weight
                all_terms.add(term)
            length += len(doc[field]) * weight
        term_frequencies.append(weighted)
        effective_lengths.append(length)
        document_terms.append(all_terms)

    count_docs = len(results)
    avg_length = sum(effective_lengths) / max(1, count_docs)
    doc_frequency = Counter(term for terms_in_doc in document_terms for term in terms_in_doc)
    unique_query = list(dict.fromkeys(query_terms))
    query_phrase = _phrase(query)

    for index, item in enumerate(results):
        tf_map = term_frequencies[index]
        doc_length = effective_lengths[index]
        score = 0.0
        matched = 0
        for term in unique_query:
            tf = tf_map.get(term, 0.0)
            if tf <= 0:
                continue
            matched += 1
            df = doc_frequency.get(term, 0)
            idf = log(1.0 + (count_docs - df + 0.5) / (df + 0.5))
            denominator = tf + K1 * (1.0 - B + B * doc_length / max(avg_length, 1e-9))
            score += idf * (tf * (K1 + 1.0) / denominator)

        coverage = matched / max(1, len(unique_query))
        title_phrase = _phrase(getattr(item, "title", ""))
        snippet_phrase = _phrase(getattr(item, "snippet", ""))
        if query_phrase and query_phrase in title_phrase:
            score += 5.0
        elif query_phrase and query_phrase in snippet_phrase:
            score += 2.0
        title_terms = set(fields[index]["title"])
        title_coverage = sum(term in title_terms for term in unique_query) / max(1, len(unique_query))
        score += coverage * 2.0 + title_coverage * 1.8

        url = (getattr(item, "url", "") or "").lower()
        if re.search(r"/(?:tag|category|author|search)/", url):
            score -= 2.5
        if re.search(r"(?:facebook|instagram|pinterest|tiktok)\.com", url):
            score -= 2.0
        if matched == 0:
            score -= 1.0
        item.relevance = round(score, 4)

    return sorted(results, key=_sort_key, reverse=True)


def relevance(query, title, snippet="", url=""):
    """Single-document compatibility helper used by extraction and tests."""
    class _Item:
        provider_rank = 0
        provider = ""
        def __init__(self):
            self.title, self.snippet, self.url = title, snippet, url
            self.relevance = 0.0
    item = _Item()
    rank_results(query, [item])
    return item.relevance
