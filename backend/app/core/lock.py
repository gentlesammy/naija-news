"""Distributed Redis locking for concurrency protection.

This module is part of core/ and imports no application layers.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Generator
from contextlib import contextmanager

import redis

logger = logging.getLogger(__name__)

# Safe release Lua script: deletes the key only if its value matches our token
_RELEASE_SCRIPT = """
if redis.call("get", KEYS[1]) == ARGV[1] then
    return redis.call("del", KEYS[1])
else
    return 0
end
"""


class DistributedLock:
    """Redis-backed distributed lock with lease expiration and safe token release."""

    def __init__(
        self,
        redis_client: redis.Redis,
        name: str,
        timeout: int = 300,
    ) -> None:
        self._redis = redis_client
        self._name = name
        self._timeout = timeout
        self._token: str | None = None

    def acquire(self) -> bool:
        """Attempt to acquire the lock. Returns True if acquired, False otherwise."""
        token = str(uuid.uuid4())
        # SET key token NX EX timeout
        acquired = bool(self._redis.set(self._name, token, nx=True, ex=self._timeout))
        if acquired:
            self._token = token
        return acquired

    def release(self) -> bool:
        """Release the lock safely if our token is still holding the key."""
        if not self._token:
            return False

        try:
            result = self._redis.eval(_RELEASE_SCRIPT, 1, self._name, self._token)
            return bool(result)
        except Exception as exc:
            logger.warning("lock_release_failed", extra={"lock": self._name, "error": str(exc)})
            return False
        finally:
            self._token = None


@contextmanager
def redis_lock(
    redis_client: redis.Redis,
    name: str,
    timeout: int = 300,
) -> Generator[bool, None, None]:
    """Context manager for distributed Redis lock. Yields True if acquired, False otherwise."""
    lock = DistributedLock(redis_client, name, timeout=timeout)
    acquired = lock.acquire()
    try:
        yield acquired
    finally:
        if acquired:
            lock.release()
