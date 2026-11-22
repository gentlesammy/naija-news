"""Model-free bounded credential primitives; never log or repr secret material."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import struct
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from threading import BoundedSemaphore

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_HASHER = PasswordHasher(
    time_cost=2, memory_cost=19456, parallelism=1, hash_len=32, salt_len=16, type=Type.ID
)
_DUMMY_HASH = _HASHER.hash(secrets.token_urlsafe(32))
_SLOTS = BoundedSemaphore(2)
CORPUS_SHA256 = "68782d6a4a19a4768d5f15dd66bd534e7a33055cc755411e33f16d18c50fdcce"


class CredentialBusy(Exception):
    """Process hash capacity exhausted; callers fail closed without queueing."""


@contextmanager
def _slot() -> Iterator[None]:
    if not _SLOTS.acquire(blocking=False):
        raise CredentialBusy("Credential verification capacity exhausted")
    try:
        yield
    finally:
        _SLOTS.release()


def token_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@lru_cache(maxsize=1)
def _blocked_passwords() -> frozenset[str]:
    raw = (
        Path(__file__).resolve().parent.parent / "security_data/common-passwords.txt"
    ).read_bytes()
    if hashlib.sha256(raw).hexdigest() != CORPUS_SHA256:
        raise ValueError("Offline password corpus integrity failure")
    return frozenset(line.casefold() for line in raw.decode("utf-8").splitlines())


def validate_password(value: str) -> None:
    try:
        encoded = value.encode("utf-8")
    except UnicodeError:
        raise ValueError("Password must be valid UTF-8") from None
    if not 12 <= len(value) <= 128 or len(encoded) > 1024:
        raise ValueError("Password must contain 12 through 128 characters and at most 1024 bytes")
    if value.casefold() in _blocked_passwords():
        raise ValueError("Choose a password outside the offline common-password list")


def hash_password(value: str) -> str:
    validate_password(value)
    with _slot():
        return _HASHER.hash(value)


def verify_password(encoded: str | None, candidate: str) -> tuple[bool, bool]:
    """Unknown principals pay the same Argon2 cost; return valid / needs rehash."""
    try:
        size = len(candidate.encode("utf-8"))
    except UnicodeError:
        return False, False
    if not 1 <= len(candidate) <= 128 or size > 1024:
        return False, False
    with _slot():
        try:
            valid = _HASHER.verify(encoded or _DUMMY_HASH, candidate)
        except (VerificationError, InvalidHashError):
            return False, False
        return bool(encoded and valid), bool(
            encoded and valid and _HASHER.check_needs_rehash(encoded)
        )


@dataclass(frozen=True, repr=False)
class Keyring:
    active_id: str
    keys: Mapping[str, bytes] = field(repr=False)

    def __post_init__(self) -> None:
        from types import MappingProxyType

        if (
            not self.keys
            or self.active_id not in self.keys
            or any(
                not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key_id)
                or not isinstance(key, bytes)
                or len(key) != 32
                for key_id, key in self.keys.items()
            )
        ):
            raise ValueError("Invalid credential keyring")
        object.__setattr__(self, "keys", MappingProxyType(dict(self.keys)))

    def _aad(self, user_id: int, key_id: str, purpose: str) -> bytes:
        if user_id < 1 or purpose not in {"totp", "invite-delivery"}:
            raise ValueError("Invalid encryption context")
        return f"admin:v1:{user_id}:{key_id}:{purpose}".encode("ascii")

    def encrypt(
        self, user_id: int, plaintext: bytes, *, purpose: str = "totp"
    ) -> tuple[str, bytes]:
        if not 1 <= len(plaintext) <= 4096:
            raise ValueError("Invalid secret size")
        nonce = secrets.token_bytes(12)
        encrypted = AESGCM(self.keys[self.active_id]).encrypt(
            nonce, plaintext, self._aad(user_id, self.active_id, purpose)
        )
        return self.active_id, nonce + encrypted

    def decrypt(self, user_id: int, key_id: str, blob: bytes, *, purpose: str = "totp") -> bytes:
        if key_id not in self.keys or not 29 <= len(blob) <= 4124:
            raise ValueError("Invalid encrypted credential")
        try:
            return AESGCM(self.keys[key_id]).decrypt(
                blob[:12], blob[12:], self._aad(user_id, key_id, purpose)
            )
        except InvalidTag:
            raise ValueError("Invalid encrypted credential") from None


def totp_code(secret: bytes, counter: int) -> str:
    """RFC 4226/6238 dynamic truncation; SHA1 is required by this TOTP protocol."""
    if not 20 <= len(secret) <= 64 or not 0 <= counter < 2**63:
        raise ValueError("Invalid TOTP parameters")
    digest = hmac.digest(secret, struct.pack(">Q", counter), "sha1")
    offset = digest[-1] & 15
    number = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{number % 1000000:06d}"


def matching_counter(secret: bytes, code: str, timestamp: float, last_counter: int) -> int | None:
    if not re.fullmatch(r"[0-9]{6}", code) or timestamp < 0:
        return None
    step = int(timestamp // 30)
    # Prefer the greatest matching offset; all comparisons are constant-time.
    matched = [
        counter
        for counter in (step - 1, step, step + 1)
        if counter >= 0 and hmac.compare_digest(totp_code(secret, counter), code)
    ]
    return max(matched) if matched and max(matched) > last_counter else None


def recovery_codes() -> tuple[tuple[str, ...], tuple[str, ...]]:
    codes = tuple(secrets.token_hex(16) for _ in range(10))
    return codes, tuple(token_hash(code) for code in codes)
