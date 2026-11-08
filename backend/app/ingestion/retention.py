"""Compatibility entry point; retention transactions belong to services."""

from app.services.retention import (
    BATCH_SIZE as BATCH_SIZE,
)
from app.services.retention import (
    DEFAULT_ARTICLE_RETENTION_DAYS as DEFAULT_ARTICLE_RETENTION_DAYS,
)
from app.services.retention import (
    DEFAULT_LOG_RETENTION_DAYS as DEFAULT_LOG_RETENTION_DAYS,
)
from app.services.retention import (
    RetentionResult as RetentionResult,
)
from app.services.retention import (
    prune_expired_data as prune_expired_data,
)
