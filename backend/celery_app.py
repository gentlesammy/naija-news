"""Celery entry point: ``celery -A celery_app worker`` / ``celery -A celery_app beat``.

Creates the Flask app so every task runs with full app context and config.
"""

from app import create_app

flask_app = create_app()
celery = flask_app.extensions["celery"]
