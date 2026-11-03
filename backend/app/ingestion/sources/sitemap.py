"""Google News XML Sitemap source adapter."""

from __future__ import annotations

import logging
from urllib.parse import urlsplit

import defusedxml.ElementTree as DefusedET

from app.ingestion.sources.base import RawEntry

logger = logging.getLogger(__name__)

# Common sitemap XML namespaces
_NAMESPACES = {
    "s": "http://www.sitemaps.org/schemas/sitemap/0.9",
    "news": "http://www.google.com/schemas/sitemap-news/0.9",
    "image": "http://www.google.com/schemas/sitemap-image/1.1",
}


def _is_http_url(url: str | None) -> bool:
    if not url:
        return False
    clean = url.strip()
    try:
        scheme = urlsplit(clean).scheme.lower()
        return scheme in ("http", "https")
    except Exception:
        return False


class NewsSitemapSourceAdapter:
    """Adapter for parsing Google News XML sitemaps using defusedxml."""

    def parse(self, content: bytes, *, feed_url: str | None = None) -> list[RawEntry]:
        """Parse XML sitemap bytes into RawEntry objects."""
        try:
            root = DefusedET.fromstring(content)
        except Exception as exc:
            logger.warning(
                "sitemap_parse_failed",
                extra={"feed_url": feed_url, "error": str(exc)},
            )
            return []

        results: list[RawEntry] = []

        # Find all <url> elements regardless of namespace prefix
        for url_elem in root.iter():
            tag = url_elem.tag
            if not (tag.endswith("url") or tag == "url"):
                continue

            loc_text = ""
            lastmod_text: str | None = None
            title_text = ""
            pub_date_text: str | None = None
            author_text: str | None = None
            image_candidates: list[str] = []

            for child in url_elem:
                child_tag = child.tag

                if child_tag.endswith("loc") and not child_tag.startswith(
                    "{" + _NAMESPACES["image"] + "}"
                ):
                    loc_text = (child.text or "").strip()
                elif child_tag.endswith("lastmod"):
                    lastmod_text = (child.text or "").strip() or None
                elif child_tag.endswith("news"):
                    # Parse news child elements
                    for news_child in child:
                        n_tag = news_child.tag
                        if n_tag.endswith("title"):
                            title_text = (news_child.text or "").strip()
                        elif n_tag.endswith("publication_date"):
                            pub_date_text = (news_child.text or "").strip() or None
                        elif n_tag.endswith("publication"):
                            for pub_child in news_child:
                                if pub_child.tag.endswith("name"):
                                    author_text = (pub_child.text or "").strip() or None
                elif child_tag.endswith("image"):
                    for img_child in child:
                        if img_child.tag.endswith("loc") and img_child.text:
                            candidate = img_child.text.strip()
                            if _is_http_url(candidate) and candidate not in image_candidates:
                                image_candidates.append(candidate)

            if not loc_text:
                continue

            published_at = pub_date_text or lastmod_text

            results.append(
                RawEntry(
                    title=title_text,
                    link=loc_text,
                    guid=loc_text,
                    summary=None,
                    published_at=published_at,
                    author=author_text,
                    feed_categories=[],
                    image_candidates=image_candidates,
                )
            )

        return results
