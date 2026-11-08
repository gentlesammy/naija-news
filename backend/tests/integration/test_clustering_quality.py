"""Recorded real headline pairs; metrics call the actual PostgreSQL proposer."""

import hashlib
import json
import logging
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
import yaml

from app.core.text import normalise_text
from app.extensions import db
from app.models.articles import ArticleTag
from app.models.categories import Category
from app.models.publishers import Feed
from app.services.clustering import ClusteringInput, propose_cluster
from tests.factories import (
    create_article,
    create_category,
    create_feed,
    create_publisher,
    create_story_cluster,
    create_tag,
)

pytestmark = pytest.mark.integration
logger = logging.getLogger(__name__)
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/clustering"


def load_fixture() -> dict[str, Any]:
    # Heterogeneous recorded YAML is validated by the integrity test below.
    fixture = yaml.safe_load((FIXTURES / "labelled.yaml").read_text(encoding="utf-8"))
    assert (
        fixture["corpus_sha256"]
        == hashlib.sha256((FIXTURES / "corpus.json").read_bytes()).hexdigest()
    )
    return fixture


def test_fixture_integrity() -> None:
    fixture = load_fixture()
    articles = {a["id"]: a for a in fixture["articles"]}
    pairs = fixture["pairs"]
    originals = {
        a["id"]: a
        for a in json.loads((FIXTURES / "corpus.json").read_text(encoding="utf-8"))["articles"]
    }
    from app.core.text import contains_phrase

    publishers = yaml.safe_load((FIXTURES.parents[2] / "seeds/publishers.yaml").read_text())
    defaults = {p["slug"]: p["feeds"][0]["default_category_slug"] for p in publishers}
    for article in articles.values():
        if article["id"].startswith("h"):
            original = originals[article["id"]]
            for field in ("title", "url", "publisher", "published_at"):
                assert article[field] == original[field]
        assert article["primary_category"] == defaults.get(article["publisher"], "top-stories")
        assert set(article["tags"]) == {
            tag
            for tag, aliases in fixture["lexicon"].items()
            if any(
                contains_phrase(normalise_text(article["title"]), normalise_text(a))
                for a in aliases
            )
        }
    assert len(pairs) == 300
    assert len({tuple(sorted((p["left"], p["right"]))) for p in pairs}) == 300
    split_articles = {}
    for split, total in (("development", 200), ("holdout", 100)):
        selected = [p for p in pairs if p["split"] == split]
        assert len(selected) == total
        assert sum(p["same_story"] for p in selected) >= 5
        split_articles[split] = {p[key] for p in selected for key in ("left", "right")}
        for pair in selected:
            left, right = articles[pair["left"]], articles[pair["right"]]
            assert isinstance(pair["same_story"], bool)
            assert left["split"] == right["split"] == split
            assert pair["same_story"] == (left["event"] == right["event"])
            assert left["publisher"] != right["publisher"]
            assert left["url"].startswith("https://") and right["url"].startswith("https://")
    assert not split_articles["development"] & split_articles["holdout"]
    assert not (
        {articles[a]["event"] for a in split_articles["development"]}
        & {articles[a]["event"] for a in split_articles["holdout"]}
    )
    assert json.loads((FIXTURES / "corpus.json").read_text(encoding="utf-8"))["failures"] == []


def evaluate(split: str) -> dict[str, Any]:
    fixture = load_fixture()
    articles = {a["id"]: a for a in fixture["articles"]}
    categories = {
        slug: create_category(slug=slug).id
        for slug in sorted({a["primary_category"] for a in articles.values()})
    }
    tags = {slug: create_tag(slug=slug).id for slug in fixture["lexicon"]}
    publishers = {}
    for slug in sorted({a["publisher"] for a in articles.values()}):
        host = urlsplit(
            next(a["url"] for a in articles.values() if a["publisher"] == slug)
        ).hostname
        publisher = create_publisher(
            slug=slug, website_url=f"https://{host}", allowed_domains=[host]
        )
        feed = create_feed(
            publisher=publisher,
            default_category=db.session.get(
                Category,
                categories[
                    next(a["primary_category"] for a in articles.values() if a["publisher"] == slug)
                ],
            ),
            approval_status="approved",
        )
        publishers[slug] = (publisher.id, feed.id)
    db.session.commit()
    tp = fp = fn = tn = 0
    failures = []
    scored = []
    for pair in fixture["pairs"]:
        if pair["split"] != split:
            continue
        left, right = articles[pair["left"]], articles[pair["right"]]
        savepoint = db.session.begin_nested()
        try:
            pub_id, feed_id = publishers[right["publisher"]]
            feed = db.session.get(Feed, feed_id)
            cluster = create_story_cluster(
                primary_category=db.session.get(Category, categories[right["primary_category"]])
            )
            assert cluster.primary_category_id == categories[right["primary_category"]]
            article = create_article(
                feed=feed,
                publisher=feed.publisher,
                story_cluster=cluster,
                title=right["title"],
                url=right["url"],
                title_normalised=normalise_text(right["title"]),
                published_at=datetime.fromisoformat(right["published_at"]),
            )
            article.title = right["title"]
            db.session.add_all(
                ArticleTag(article_id=article.id, tag_id=tags[t], source="manual")
                for t in right["tags"]
            )
            db.session.flush()
            pub_id, feed_id = publishers[left["publisher"]]
            proposal = propose_cluster(
                ClusteringInput(
                    pub_id,
                    feed_id,
                    normalise_text(left["title"]),
                    datetime.fromisoformat(left["published_at"]),
                    categories[left["primary_category"]],
                    frozenset(tags[t] for t in left["tags"]),
                )
            )
            predicted = proposal.action == "join"
            expected = pair["same_story"]
            tp += int(predicted and expected)
            fp += int(predicted and not expected)
            fn += int(not predicted and expected)
            tn += int(not predicted and not expected)
            scored.append(
                {**pair, "score": proposal.best_candidate.score if proposal.best_candidate else 0.0}
            )
            if predicted != expected:
                failures.append(
                    {
                        **pair,
                        "action": proposal.action,
                        "score": proposal.best_candidate.score if proposal.best_candidate else None,
                    }
                )
        finally:
            savepoint.rollback()
    return {
        "split": split,
        "precision": tp / (tp + fp) if tp + fp else 0.0,
        "recall": tp / (tp + fn) if tp + fn else 0.0,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "failures": failures,
        "scored": scored,
    }


@pytest.mark.parametrize("split", ["development", "holdout"])
def test_clustering_quality(
    integration_app: object,
    clean_database: None,
    split: str,
    record_property: Callable[[str, object], None],
    tmp_path: Path,
    pytestconfig: pytest.Config,
) -> None:
    results = evaluate(split)
    record_property("clustering_quality", json.dumps(results))
    (tmp_path / "quality.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    if evidence := pytestconfig.getoption("--phase3-evidence-dir"):
        evidence.mkdir(parents=True, exist_ok=True)
        (evidence / f"clustering-{split}.json").write_text(
            json.dumps(results, indent=2) + "\n", encoding="utf-8"
        )
    logger.warning(
        "clustering_quality %s", json.dumps({k: v for k, v in results.items() if k != "scored"})
    )
    summary = {k: v for k, v in results.items() if k != "scored"}
    if split == "development":
        grid = []
        for threshold in (0.2, 0.225, 0.25, 0.275, 0.3, 0.325, 0.35, 0.375, 0.4, 0.425, 0.45):
            tp = sum(p["same_story"] and p["score"] >= threshold for p in results["scored"])
            fp = sum(not p["same_story"] and p["score"] >= threshold for p in results["scored"])
            positives = sum(p["same_story"] for p in results["scored"])
            grid.append(
                {
                    "threshold": threshold,
                    "precision": tp / (tp + fp) if tp + fp else 0,
                    "recall": tp / positives,
                }
            )
        logger.warning("development_threshold_grid %s", json.dumps(grid))
    assert results["precision"] >= 0.9, summary
    assert results["recall"] >= 0.7, summary
