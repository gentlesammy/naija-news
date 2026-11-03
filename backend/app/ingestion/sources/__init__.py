"""Source adapters registry and protocols."""

from __future__ import annotations

from app.ingestion.sources.base import RawEntry, SourceAdapter
from app.ingestion.sources.rss import RSSSourceAdapter
from app.ingestion.sources.sitemap import NewsSitemapSourceAdapter

_ADAPTERS: dict[str, SourceAdapter] = {
    "rss": RSSSourceAdapter(),
    "news_sitemap": NewsSitemapSourceAdapter(),
}


def get_adapter(source_type: str) -> SourceAdapter:
    """Retrieve the registered SourceAdapter for source_type."""
    adapter = _ADAPTERS.get(source_type)
    if adapter is None:
        supported = sorted(_ADAPTERS.keys())
        raise ValueError(f"Unsupported source_type {source_type!r}; expected one of {supported}")
    return adapter


__all__ = [
    "NewsSitemapSourceAdapter",
    "RSSSourceAdapter",
    "RawEntry",
    "SourceAdapter",
    "get_adapter",
]
