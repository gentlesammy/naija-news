"""Clock, corruption, and fill-race contracts without database or network access."""

from types import SimpleNamespace

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app.core import response_cache as cache
from app.errors import NotFound


@pytest.fixture
def store(app, monkeypatch):
    class Store:
        def __init__(self):
            self.values = {}
            self.writes = []
            self.identity = "first"
            self.clock = 1000.0

        def get(self, key):
            return self.values.get(key)

        def set(self, key, value, **options):
            self.values[key] = value
            self.writes.append((key, value, options))
            return True

    memory = Store()
    app.extensions["redis"] = memory
    monkeypatch.setattr(cache, "now", lambda: memory.clock)
    monkeypatch.setattr(
        cache, "read_versions", lambda scopes: SimpleNamespace(identity=memory.identity)
    )
    with app.app_context():
        yield memory


def read(load, **kwargs):
    return cache.read_representation(
        variant={"endpoint": "test", "limit": 20},
        scopes=["tags"],
        load=load,
        validate=lambda payload: None,
        **kwargs,
    )


def test_hits_and_expiry_never_renew_original_age(store):
    calls = []

    def load():
        calls.append(1)
        return {"data": {"name": str(len(calls))}, "meta": {}}

    first = read(load)
    store.clock += 59
    hit = read(load)
    assert hit == first and len(store.writes) == 1 and len(calls) == 1
    assert store.writes[0][2]["px"] == 60000
    store.clock += 1
    fresh = read(load)
    assert fresh.generated_at == 1060 and fresh.payload["data"]["name"] == "2"


@pytest.mark.parametrize(
    "raw",
    ["not-json", "[]", "{}", "null", "NaN", "x" * (cache.MAX_BYTES + 1)],
    ids=["malformed", "array", "object", "null", "nan", "oversize"],
)
def test_corrupt_or_oversized_values_are_replaced(store, raw):
    read(lambda: {"data": [], "meta": {}})
    key = store.writes[0][0]
    store.values[key] = raw
    assert read(lambda: {"data": ["fresh"], "meta": {}}).payload["data"] == ["fresh"]
    assert len(store.writes) == 2


def test_payload_checksum_and_projection_validation_prevent_reuse(store):
    import json

    read(lambda: {"data": ["old"], "meta": {}})
    key = store.writes[0][0]
    body = json.loads(store.values[key])
    body["payload"]["data"] = ["corrupt"]
    store.values[key] = json.dumps(body)
    assert read(lambda: {"data": ["new"], "meta": {}}).payload["data"] == ["new"]


@pytest.mark.parametrize("operation", ["get", "set", "versions", "unicode"])
def test_failures_return_no_store_results(store, monkeypatch, operation):
    def fail(*args, **kwargs):
        if operation == "unicode":
            raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad cache")
        raise RedisConnectionError("unavailable")

    if operation == "versions":
        monkeypatch.setattr(cache, "read_versions", fail)
    else:
        monkeypatch.setattr(store, "get" if operation == "unicode" else operation, fail)
    result = read(lambda: {"data": ["fresh"], "meta": {}})
    assert result.payload["data"] == ["fresh"] and result.identity is None


def test_commit_during_fill_cannot_relabel_old_data(store):
    calls = []

    def load():
        captured = store.identity
        calls.append(captured)
        store.identity = "committed"
        return {"data": [captured], "meta": {}}

    result = read(load)
    assert calls == ["first", "committed"] and result.payload["data"] == ["committed"]
    assert len(store.writes) == 1 and result.identity == "committed"


def test_sustained_churn_bypasses_after_one_retry(store):
    calls = []

    def load():
        calls.append(1)
        store.identity = str(len(calls))
        return {"data": [len(calls)], "meta": {}}

    result = read(load)
    assert len(calls) == 3 and result.payload["data"] == [3] and result.identity is None
    assert store.writes == []


def test_errors_are_not_cached(store):
    def load():
        raise NotFound("No public resource")

    with pytest.raises(NotFound):
        read(load)
    assert store.writes == []


def test_schema_invalid_cached_projection_is_replaced(store):
    read(lambda: {"data": ["old shape"], "meta": {}})

    def validate(payload):
        if not isinstance(payload["data"], dict):
            raise ValueError("Invalid public schema")

    result = cache.read_representation(
        variant={"endpoint": "test", "limit": 20},
        scopes=["tags"],
        load=lambda: {"data": {"name": "current shape"}, "meta": {}},
        validate=validate,
    )
    assert result.payload["data"] == {"name": "current shape"}


def test_story_epoch_and_cursor_deadline_bound_expiry(store):
    def load():
        return {"data": [], "meta": {}}

    assert read(load, time_varying=True).expires_at == 1005
    store.values.clear()
    assert read(load, deadline=1002).expires_at == 1002
