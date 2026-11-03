"""Unit tests for distributed Redis locking."""

from __future__ import annotations

from unittest.mock import MagicMock

import redis

from app.core.lock import _RELEASE_SCRIPT, DistributedLock, redis_lock


def test_distributed_lock_acquire_success() -> None:
    mock_redis = MagicMock(spec=redis.Redis)
    mock_redis.set.return_value = True

    lock = DistributedLock(mock_redis, "lock:feed:1", timeout=60)
    assert lock.acquire() is True
    assert lock._token is not None

    mock_redis.set.assert_called_once_with("lock:feed:1", lock._token, nx=True, ex=60)


def test_distributed_lock_acquire_contested() -> None:
    mock_redis = MagicMock(spec=redis.Redis)
    mock_redis.set.return_value = False

    lock = DistributedLock(mock_redis, "lock:feed:1", timeout=60)
    assert lock.acquire() is False
    assert lock._token is None

    mock_redis.set.assert_called_once()


def test_distributed_lock_release_success() -> None:
    mock_redis = MagicMock(spec=redis.Redis)
    mock_redis.set.return_value = True
    mock_redis.eval.return_value = 1

    lock = DistributedLock(mock_redis, "lock:feed:1")
    assert lock.acquire() is True
    token = lock._token

    assert lock.release() is True
    assert lock._token is None
    mock_redis.eval.assert_called_once_with(_RELEASE_SCRIPT, 1, "lock:feed:1", token)


def test_distributed_lock_release_token_mismatch() -> None:
    mock_redis = MagicMock(spec=redis.Redis)
    mock_redis.set.return_value = True
    mock_redis.eval.return_value = 0  # Key expired or held by another token

    lock = DistributedLock(mock_redis, "lock:feed:1")
    assert lock.acquire() is True

    assert lock.release() is False
    assert lock._token is None


def test_distributed_lock_release_without_acquire() -> None:
    mock_redis = MagicMock(spec=redis.Redis)

    lock = DistributedLock(mock_redis, "lock:feed:1")
    assert lock.release() is False
    mock_redis.eval.assert_not_called()


def test_distributed_lock_release_exception_handling() -> None:
    mock_redis = MagicMock(spec=redis.Redis)
    mock_redis.set.return_value = True
    mock_redis.eval.side_effect = redis.RedisError("Network failure")

    lock = DistributedLock(mock_redis, "lock:feed:1")
    assert lock.acquire() is True

    assert lock.release() is False
    assert lock._token is None


def test_redis_lock_context_manager_acquired() -> None:
    mock_redis = MagicMock(spec=redis.Redis)
    mock_redis.set.return_value = True
    mock_redis.eval.return_value = 1

    with redis_lock(mock_redis, "lock:feed:1", timeout=30) as acquired:
        assert acquired is True

    mock_redis.set.assert_called_once()
    mock_redis.eval.assert_called_once()


def test_redis_lock_context_manager_contested() -> None:
    mock_redis = MagicMock(spec=redis.Redis)
    mock_redis.set.return_value = False

    with redis_lock(mock_redis, "lock:feed:1") as acquired:
        assert acquired is False

    mock_redis.set.assert_called_once()
    mock_redis.eval.assert_not_called()
