"""Dictionary freshness, outage backoff, and Flask app isolation."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from flask import Flask
from redis.exceptions import ConnectionError as RedisConnectionError

from app.services import tags


def test_version_changes_and_missing_key_refresh_immediately(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    version = ["1"]
    loads = []
    monkeypatch.setattr(tags, "_read_dictionary_version", lambda: version[0])

    def load() -> tuple[tags.AliasRule, ...]:
        loads.append(1)
        return (tags.AliasRule(len(loads), "tinubu"),)

    monkeypatch.setattr(tags, "_load_aliases", load)
    with app.app_context():
        assert tags.get_dictionary()[0].tag_id == 1
        assert tags.get_dictionary()[0].tag_id == 1
        version[0] = "2"
        assert tags.get_dictionary()[0].tag_id == 2
        version[0] = None
        assert tags.get_dictionary()[0].tag_id == 3
    assert len(loads) == 3


def test_outage_does_not_freeze_dictionary_or_retry_redis_on_every_entry(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = [100.0]
    reads = []
    loads = []
    monkeypatch.setattr(tags, "monotonic", lambda: now[0])

    def unavailable() -> None:
        reads.append(1)
        raise RedisConnectionError("test outage")

    def load() -> tuple[tags.AliasRule, ...]:
        loads.append(1)
        return (tags.AliasRule(len(loads), "tinubu"),)

    monkeypatch.setattr(tags, "_read_dictionary_version", unavailable)
    monkeypatch.setattr(tags, "_load_aliases", load)
    with app.app_context():
        assert tags.get_dictionary()[0].tag_id == 1
        now[0] = 101
        assert tags.get_dictionary()[0].tag_id == 1
        assert len(reads) == 1
        now[0] = 159
        assert tags.get_dictionary()[0].tag_id == 1
        now[0] = 160
        assert tags.get_dictionary()[0].tag_id == 2
    assert len(loads) == 2


def test_failed_database_refresh_does_not_extend_stale_dictionary_lifetime(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = [100.0]
    monkeypatch.setattr(tags, "monotonic", lambda: now[0])
    monkeypatch.setattr(tags, "_read_dictionary_version", lambda: None)
    monkeypatch.setattr(tags, "_load_aliases", lambda: (tags.AliasRule(1, "tinubu"),))

    def unavailable() -> tuple[tags.AliasRule, ...]:
        raise RuntimeError("test database outage")

    with app.app_context():
        tags.get_dictionary()
        now[0] = 160
        monkeypatch.setattr(tags, "_load_aliases", unavailable)
        with pytest.raises(RuntimeError, match="database outage"):
            tags.get_dictionary()
        monkeypatch.setattr(tags, "_load_aliases", lambda: (tags.AliasRule(2, "tinubu"),))
        assert tags.get_dictionary()[0].tag_id == 2


def test_cache_is_app_scoped_and_safe_for_concurrent_calls(
    app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    loads = []
    monkeypatch.setattr(tags, "_read_dictionary_version", lambda: "1")

    def load() -> tuple[tags.AliasRule, ...]:
        loads.append(1)
        return (tags.AliasRule(len(loads), "tinubu"),)

    def read() -> int:
        with app.app_context():
            return tags.get_dictionary()[0].tag_id

    monkeypatch.setattr(tags, "_load_aliases", load)
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(lambda _: read(), range(8))) == [1] * 8
    with Flask("other").app_context():
        assert tags.get_dictionary()[0].tag_id == 2
    assert read() == 1


@pytest.mark.parametrize("value", ["bad", "-1", "1.0"])
def test_corrupt_version_uses_bounded_fallback(
    app: Flask, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    class RedisStub:
        def get(self, key: str) -> str:
            assert key == tags.DICTIONARY_VERSION_KEY
            return value

    app.extensions["redis"] = RedisStub()
    monkeypatch.setattr(tags, "_load_aliases", lambda: ())
    with app.app_context():
        assert tags.get_dictionary() == ()
