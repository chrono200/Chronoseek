"""Provider contracts and normalized search result model."""
from dataclasses import dataclass, asdict
from typing import List, Protocol


@dataclass
class SearchResult:
    title: str
    url: str
    domain: str
    snippet: str = ""
    provider: str = "unknown"
    provider_rank: int = 0
    relevance: float = 0.0

    def to_dict(self):
        return asdict(self)


class SearchProvider(Protocol):
    name: str

    def search(self, query: str, limit: int = 10) -> List[SearchResult]:
        """Return normalized candidate results; raise on provider failure."""
        ...
