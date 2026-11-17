"""Flask-SQLAlchemy models.

Import every model module here so Flask-Migrate's autogenerate can see all tables.
"""

from app.models.accounts import (
    AdminChallenge,
    AdminInvite,
    AdminRecoveryCode,
    AdminSession,
    AdminUser,
)
from app.models.articles import Article, ArticleCategory, ArticleFlag, ArticleTag
from app.models.audit import AuditLog
from app.models.base import TimestampMixin
from app.models.categories import Category, CategoryMapping, UnmappedLabelObservation
from app.models.notifications import NotificationIntent
from app.models.public_reads import PublicReadState
from app.models.publishers import Feed, FetchRun, Publisher, RejectedItem
from app.models.reviews import ReviewItem
from app.models.stories import ClusterDecision, StoryCluster
from app.models.tags import Tag, TagAlias

__all__ = [
    "AdminChallenge",
    "AdminInvite",
    "AdminRecoveryCode",
    "AdminSession",
    "AdminUser",
    "Article",
    "ArticleCategory",
    "ArticleFlag",
    "ArticleTag",
    "AuditLog",
    "Category",
    "CategoryMapping",
    "ClusterDecision",
    "Feed",
    "FetchRun",
    "NotificationIntent",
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
