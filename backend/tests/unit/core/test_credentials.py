"""Cryptographic known answers, bounds and fail-closed credential configuration."""

import base64
import json
import secrets

import pytest

from app import create_app
from app.config import ConfigError
from app.core import credentials as c


def test_password_hash_preserves_exact_text_and_uses_reviewed_parameters():
    candidate = "A sufficiently unusual phrase 2026!"
    digest = c.hash_password(candidate)
    assert "$argon2id$v=19$m=19456,t=2,p=1$" in digest
    assert c.verify_password(digest, candidate) == (True, False)
    assert c.verify_password(digest, candidate + " ") == (False, False)
    assert c.verify_password(None, candidate) == (False, False)
    assert c.verify_password("invalid", candidate) == (False, False)


@pytest.mark.parametrize("candidate", ["short", "x" * 129, "unbelievable", "SCANDINAVIAN"])
def test_invalid_or_common_passwords_cannot_be_created(candidate):
    with pytest.raises(ValueError):
        c.hash_password(candidate)


def test_surrogate_password_input_fails_without_an_encoding_exception():
    candidate = "synthetic password \ud800"
    with pytest.raises(ValueError, match="UTF-8"):
        c.hash_password(candidate)
    assert c.verify_password(None, candidate) == (False, False)


def test_corpus_integrity_and_hash_admission(monkeypatch):
    c._blocked_passwords.cache_clear()
    with monkeypatch.context() as patch:
        patch.setattr(c.Path, "read_bytes", lambda _self: b"tampered")
        with pytest.raises(ValueError, match="integrity"):
            c.hash_password("Another uncommon phrase 2040!")
    c._blocked_passwords.cache_clear()
    assert c._SLOTS.acquire(False) and c._SLOTS.acquire(False)
    try:
        with pytest.raises(c.CredentialBusy):
            c.verify_password(None, "Another uncommon phrase 2040!")
    finally:
        c._SLOTS.release()
        c._SLOTS.release()


def test_successful_old_hash_proof_requests_upgrade():
    from argon2 import PasswordHasher

    candidate = "A unique fixture phrase for rehash 2040"
    legacy = PasswordHasher(time_cost=1, memory_cost=19456, parallelism=1).hash(candidate)
    assert c.verify_password(legacy, candidate) == (True, True)
    assert c.verify_password(legacy, candidate + "wrong") == (False, False)
    assert c.verify_password(c.hash_password(candidate), candidate) == (True, False)


def test_aes_context_nonce_tampering_key_rotation_and_secret_repr():
    old, new = secrets.token_bytes(32), secrets.token_bytes(32)
    ring = c.Keyring("old", {"old": old})
    key_id, encrypted = ring.encrypt(1, b"factor secret for fixture")
    assert encrypted != ring.encrypt(1, b"factor secret for fixture")[1]
    assert (
        c.Keyring("new", {"old": old, "new": new}).decrypt(1, key_id, encrypted)
        == b"factor secret for fixture"
    )
    assert repr(old) not in repr(ring)
    for account, key, blob, purpose in [
        (2, "old", encrypted, "totp"),
        (1, "missing", encrypted, "totp"),
        (1, "old", encrypted[:-1] + bytes([encrypted[-1] ^ 1]), "totp"),
        (1, "old", b"short", "totp"),
        (1, "old", encrypted, "invite-delivery"),
    ]:
        with pytest.raises(ValueError):
            ring.decrypt(account, key, blob, purpose=purpose)
    with pytest.raises(ValueError):
        c.Keyring("old", {"old": new}).decrypt(1, key_id, encrypted)


def test_totp_known_answer_offsets_replay_and_malformed_codes():
    secret = b"12345678901234567890"  # RFC 6238 public test vector, not a credential.
    assert c.totp_code(secret, 1) == "287082"
    for offset in [-1, 0, 1]:
        counter = 100 + offset
        code = c.totp_code(secret, counter)
        assert c.matching_counter(secret, code, 3000, -1) == counter
        assert c.matching_counter(secret, code, 3000, counter) is None
    assert c.matching_counter(secret, c.totp_code(secret, 98), 3000, -1) is None
    assert c.matching_counter(secret, "\uff11\uff12\uff13\uff14\uff15\uff16", 3000, -1) is None
    assert c.matching_counter(secret, "bad", 3000, -1) is None


def test_recovery_codes_have_entropy_and_hash_only_lookup_values():
    codes, hashes = c.recovery_codes()
    assert len(set(codes)) == len(set(hashes)) == 10
    assert all(len(code) == 32 for code in codes)
    assert all(
        c.token_hash(code) == digest and code != digest
        for code, digest in zip(codes, hashes, strict=True)
    )


def test_enabled_keyring_is_required_without_exposing_values():
    key = base64.b64encode(secrets.token_bytes(32)).decode()
    app = create_app(
        "testing",
        overrides={
            "ADMIN_CREDENTIALS_ENABLED": True,
            "ADMIN_CREDENTIAL_KEY_ID": "test-v1",
            "ADMIN_CREDENTIAL_KEYS": json.dumps({"test-v1": key}),
        },
    )
    assert isinstance(app.extensions["admin_credential_keyring"], c.Keyring)
    for bad in ["", "{}", "[]", json.dumps({"test-v1": "invalid"})]:
        with pytest.raises(ConfigError) as error:
            create_app(
                "testing",
                overrides={"ADMIN_CREDENTIALS_ENABLED": True, "ADMIN_CREDENTIAL_KEYS": bad},
            )
        assert key not in str(error.value)
