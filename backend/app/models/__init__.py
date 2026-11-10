"""Flask-SQLAlchemy models.

Import every model module here so Flask-Migrate's autogenerate can see all tables.
"""

from app.models.articles import Article, ArticleCategory, ArticleFlag, ArticleTag
from app.models.base import TimestampMixin
from app.models.categories import Category, CategoryMapping, UnmappedLabelObservation
from app.models.media import Image
from app.models.public_reads import PublicReadState
from app.models.publishers import Feed, FetchRun, Publisher, RejectedItem
from app.models.reviews import ReviewItem
from app.models.stories import ClusterDecision, StoryCluster
from app.models.tags import Tag, TagAlias

__all__ = [
    "Article",
    "ArticleCategory",
    "ArticleFlag",
    "ArticleTag",
    "Category",
    "CategoryMapping",
    "ClusterDecision",
    "Feed",
    "FetchRun",
    "Image",
    "PublicReadState",
    "Publisher",
    "RejectedItem",
    "ReviewItem",
    "StoryCluster",
    "Tag",
    "TagAlias",
    "TimestampMixin",
    "UnmappedLabelObservation",
]
