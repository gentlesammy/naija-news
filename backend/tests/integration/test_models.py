"""Integration tests for model constraints, cascades, and relationships against PostgreSQL."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.articles import Article, ArticleCategory, ArticleTag
from app.models.categories import CategoryMapping
from app.models.tags import TagAlias
from tests.factories import (
    create_article,
    create_category,
    create_feed,
    create_publisher,
    create_story_cluster,
    create_tag,
)

pytestmark = [pytest.mark.integration]


def test_article_url_hash_uniqueness(integration_app: object, clean_database: None) -> None:
    """Duplicate url_hash must raise an IntegrityError."""
    pub = create_publisher()
    feed = create_feed(publisher=pub)
    cluster = create_story_cluster()

    create_article(
        publisher=pub,
        feed=feed,
        story_cluster=cluster,
        url="https://example.com/item1",
    )
    db.session.commit()

    with pytest.raises(IntegrityError):
        create_article(
            publisher=pub,
            feed=feed,
            story_cluster=cluster,
            url="https://example.com/item1",  # identical url_hash
        )
        db.session.flush()
    db.session.rollback()


def test_article_feed_guid_uniqueness(integration_app: object, clean_database: None) -> None:
    """Duplicate (feed_id, guid) raises IntegrityError.

    Nullable guid and different feeds are allowed.
    """
    pub = create_publisher()
    feed1 = create_feed(publisher=pub)
    feed2 = create_feed(publisher=pub)
    cluster = create_story_cluster()

    # Same guid on different feeds is allowed
    create_article(publisher=pub, feed=feed1, story_cluster=cluster, guid="guid-100")
    create_article(publisher=pub, feed=feed2, story_cluster=cluster, guid="guid-100")
    db.session.commit()

    # Same guid on same feed raises IntegrityError
    with pytest.raises(IntegrityError):
        create_article(publisher=pub, feed=feed1, story_cluster=cluster, guid="guid-100")
        db.session.flush()
    db.session.rollback()

    # Multiple null guids on same feed are allowed
    # (PostgreSQL unique constraint permits multiple NULLs)
    art_null_1 = create_article(publisher=pub, feed=feed1, story_cluster=cluster, guid=None)
    art_null_2 = create_article(publisher=pub, feed=feed1, story_cluster=cluster, guid=None)
    db.session.commit()
    assert art_null_1.id is not None
    assert art_null_2.id is not None


def test_article_story_cluster_not_null(integration_app: object, clean_database: None) -> None:
    """Every article must have a story_cluster_id (NOT NULL constraint)."""
    pub = create_publisher()
    feed = create_feed(publisher=pub)
    db.session.commit()

    now = datetime.now(UTC)
    art = Article(
        publisher_id=pub.id,
        feed_id=feed.id,
        story_cluster_id=None,  # type: ignore[arg-type]
        url="https://example.com/unclustered",
        canonical_url="https://example.com/unclustered",
        url_hash="abcdef0123456789",
        content_hash="abcdef0123456789",
        title="Unclustered",
        title_normalised="unclustered",
        published_at=now,
        fetched_at=now,
    )
    db.session.add(art)
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()


def test_story_cluster_lead_article_circular_fk(
    integration_app: object, clean_database: None
) -> None:
    """StoryCluster lead_article_id can be set and cleared without circular FK failure."""
    pub = create_publisher()
    feed = create_feed(publisher=pub)
    cluster = create_story_cluster()

    article = create_article(publisher=pub, feed=feed, story_cluster=cluster)
    db.session.commit()

    cluster.lead_article = article
    db.session.commit()

    assert cluster.lead_article_id == article.id
    assert cluster.lead_article.title == article.title

    # Article deletion sets lead_article_id to NULL (ondelete='SET NULL')
    db.session.delete(article)
    db.session.commit()

    db.session.refresh(cluster)
    assert cluster.lead_article_id is None


def test_cascade_delete_article(integration_app: object, clean_database: None) -> None:
    """Deleting an article cascades to article_categories and article_tags."""
    pub = create_publisher()
    feed = create_feed(publisher=pub)
    cluster = create_story_cluster()
    cat = create_category()
    tag = create_tag()

    article = create_article(publisher=pub, feed=feed, story_cluster=cluster)
    art_cat = ArticleCategory(article=article, category=cat, source="feed")
    art_tag = ArticleTag(article=article, tag=tag, source="alias_match")
    db.session.add_all([art_cat, art_tag])
    db.session.commit()

    art_id = article.id
    db.session.delete(article)
    db.session.commit()

    # Verify join records are deleted
    remaining_cats = (
        db.session.execute(db.select(ArticleCategory).where(ArticleCategory.article_id == art_id))
        .scalars()
        .all()
    )
    remaining_tags = (
        db.session.execute(db.select(ArticleTag).where(ArticleTag.article_id == art_id))
        .scalars()
        .all()
    )
    assert len(remaining_cats) == 0
    assert len(remaining_tags) == 0


def test_tag_alias_uniqueness_and_cascade(integration_app: object, clean_database: None) -> None:
    """Tag aliases must be globally unique; deleting a tag cascades to its aliases."""
    tag1 = create_tag()
    tag2 = create_tag()

    alias1 = TagAlias(tag=tag1, alias="lagos state")
    db.session.add(alias1)
    db.session.commit()

    # Duplicate alias under different tag raises IntegrityError
    alias_dup = TagAlias(tag=tag2, alias="lagos state")
    db.session.add(alias_dup)
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()

    # Deleting tag1 cascades to alias1
    tag1_id = tag1.id
    db.session.delete(tag1)
    db.session.commit()

    aliases = (
        db.session.execute(db.select(TagAlias).where(TagAlias.tag_id == tag1_id)).scalars().all()
    )
    assert len(aliases) == 0


def test_category_mappings_uniqueness(integration_app: object, clean_database: None) -> None:
    """Category mappings enforce unique (scope, scope_id, source_label_normalised)."""
    cat = create_category()
    pub = create_publisher()

    mapping1 = CategoryMapping(
        scope="publisher",
        scope_id=pub.id,
        source_label_normalised="metro",
        category=cat,
    )
    db.session.add(mapping1)
    db.session.commit()

    # Same scope, scope_id, and label raises IntegrityError
    mapping_dup = CategoryMapping(
        scope="publisher",
        scope_id=pub.id,
        source_label_normalised="metro",
        category=cat,
    )
    db.session.add(mapping_dup)
    with pytest.raises(IntegrityError):
        db.session.flush()
    db.session.rollback()
