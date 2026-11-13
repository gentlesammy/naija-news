"""Contract-field reuse must not share schema state across apps or worker threads."""

from concurrent.futures import ThreadPoolExecutor

from app import create_app
from app.schemas.articles import ArticleListSchema
from app.services.public_cache import response_schema


def test_response_schemas_are_reused_without_cross_app_or_thread_state(app):
    def observe(application):
        with application.app_context():
            first = response_schema(ArticleListSchema)
            assert response_schema(ArticleListSchema) is first
            return first

    original = observe(app)
    assert observe(app) is original
    assert observe(create_app("testing")) is not original
    with ThreadPoolExecutor(max_workers=1) as pool:
        threaded = pool.submit(observe, app).result(timeout=30)
    assert threaded is not original
    assert observe(app) is original
