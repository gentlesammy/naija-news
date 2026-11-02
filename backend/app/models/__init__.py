"""Flask-SQLAlchemy models.

Import every model module here so Flask-Migrate's autogenerate can see all tables.
Milestone 1 defines no tables; domain models arrive in Phase 1.
"""

from app.models.base import TimestampMixin

__all__ = ["TimestampMixin"]
