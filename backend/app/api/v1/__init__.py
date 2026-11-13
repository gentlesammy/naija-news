"""Version 1 of the public API. Every Blueprint here is mounted under /api/v1."""

from flask_smorest import Api

from app.api.v1 import articles, categories, health, publishers, search, stories, tags, updates

API_V1_PREFIX = "/api/v1"

BLUEPRINTS = (
    health.blp,
    articles.blp,
    categories.blp,
    tags.blp,
    publishers.blp,
    stories.blp,
    updates.blp,
    search.blp,
)


def register_blueprints(api: Api) -> None:
    for blp in BLUEPRINTS:
        api.register_blueprint(blp, url_prefix=f"{API_V1_PREFIX}{blp.url_prefix or ''}")
