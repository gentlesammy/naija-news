"""Celery tasks: thin wrappers that call ingestion/ or services/ (architecture.md §5).

Register each new task module in ``BaseConfig.CELERY_TASK_MODULES``.
"""
