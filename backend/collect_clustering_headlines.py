"""Developer-only corpus collection from approved launch feeds; never run by tests.

Run from backend: python collect_clustering_headlines.py
Uses the same SSRF-protected stage 1 fetcher and stage 2 adapters as ingestion.
Stores headline metadata only; does not seed, ingest, or mutate the database.
"""

from __future__ import annotations

import argparse
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from app import create_app
from app.core.text import clean_html_text, parse_datetime_wat
from app.ingestion.stages.fetch import fetch_source
from app.ingestion.stages.parse import parse_source
from app.ingestion.stages.validate import is_domain_allowed

logger = logging.getLogger(__name__)


def collect(*, replace_snapshot: bool = False) -> None:
    root = Path(__file__).resolve().parent
    destination = root / "tests/fixtures/clustering/corpus.json"
    if destination.exists() and not replace_snapshot:
        raise FileExistsError("Snapshot exists; --replace-snapshot requires reviewing all labels.")
    publishers = yaml.safe_load((root / "seeds/publishers.yaml").read_text(encoding="utf-8"))
    captured_at = datetime.now(UTC)
    articles: list[dict[str, object]] = []
    failures: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    for publisher in publishers:
        for feed in publisher["feeds"]:
            response = fetch_source(feed["url"])
            if not response.is_success:
                failures.append(
                    {"publisher": publisher["slug"], "error": response.error or "fetch failed"}
                )
                logger.warning("corpus_feed_failed", extra={"publisher": publisher["slug"]})
                continue
            try:
                entries = parse_source(feed["source_type"], response.content, feed_url=feed["url"])
            except Exception:
                logger.exception("corpus_parse_failed", extra={"publisher": publisher["slug"]})
                failures.append({"publisher": publisher["slug"], "error": "parse failed"})
                continue
            count = 0
            for entry in entries[:100]:
                title = clean_html_text(entry.title)
                parts = urlsplit(entry.link)
                if (
                    not title
                    or entry.link in seen_urls
                    or parts.scheme not in ("http", "https")
                    or not parts.hostname
                    or not is_domain_allowed(parts.hostname, publisher["allowed_domains"])
                ):
                    continue
                seen_urls.add(entry.link)
                articles.append(
                    {
                        "id": f"h{len(articles) + 1:04d}",
                        "publisher": publisher["slug"],
                        "title": title,
                        "url": entry.link,
                        "feed_url": feed["url"],
                        "published_at": parse_datetime_wat(
                            entry.published_at, fetched_at=captured_at
                        ).isoformat(),
                        "raw_published_at": entry.published_at,
                        "captured_at": captured_at.isoformat(),
                    }
                )
                count += 1
            logger.info(
                "corpus_feed_collected", extra={"publisher": publisher["slug"], "count": count}
            )
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(
            {"captured_at": captured_at.isoformat(), "articles": articles, "failures": failures},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    logger.info("corpus_saved", extra={"count": len(articles), "path": str(destination)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replace-snapshot", action="store_true")
    args = parser.parse_args()
    with create_app().app_context():
        collect(replace_snapshot=args.replace_snapshot)
