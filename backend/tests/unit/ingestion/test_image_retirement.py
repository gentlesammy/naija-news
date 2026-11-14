"""Publisher image candidates never leave the feed adapter."""

from dataclasses import fields

import pytest

from app.core.entries import ValidatedEntry
from app.ingestion.sources.base import RawEntry
from app.ingestion.sources.rss import RSSSourceAdapter
from app.ingestion.sources.sitemap import NewsSitemapSourceAdapter


@pytest.mark.parametrize("adapter", [RSSSourceAdapter(), NewsSitemapSourceAdapter()])
def test_adapters_ignore_publisher_images(adapter):
    if isinstance(adapter, RSSSourceAdapter):
        content = b"""<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/">
        <channel><title>News</title><item><title>A public headline</title>
        <link>https://example.com/news</link><media:content url="http://127.0.0.1/image.jpg"
        type="image/jpeg"/><description>&lt;img src="https://example.com/photo.jpg"/&gt;
        Article summary</description></item></channel></rss>"""
    else:
        content = b"""<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">
        <url><loc>https://example.com/news</loc><image:image>
        <image:loc>http://127.0.0.1/image.jpg</image:loc></image:image></url></urlset>"""
    entries = adapter.parse(content)
    assert len(entries) == 1 and entries[0].link == "https://example.com/news"
    assert not hasattr(entries[0], "image_candidates")


def test_entry_contracts_have_no_image_metadata():
    assert "image_candidates" not in {field.name for field in fields(RawEntry)}
    assert "image_url" not in {field.name for field in fields(ValidatedEntry)}
