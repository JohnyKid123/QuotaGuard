"""SHA-256 API key hashing and verification tests."""

from __future__ import annotations

from quotaguard.storage.hashing import (
    generate_api_key,
    hash_api_key,
    key_prefix,
    verify_api_key,
)


def test_generated_keys_use_live_prefix() -> None:
    key = generate_api_key("qg_live_")
    assert key.startswith("qg_live_")
    assert len(key) > len("qg_live_")


def test_hash_is_sha256_hex_and_never_plaintext() -> None:
    key = "qg_live_example-secret"
    digest = hash_api_key(key)
    assert digest != key
    assert len(digest) == 64
    assert all(char in "0123456789abcdef" for char in digest)
    assert hash_api_key(key) == digest


def test_verify_accepts_matching_key_and_rejects_others() -> None:
    key = generate_api_key()
    digest = hash_api_key(key)
    assert verify_api_key(key, digest) is True
    assert verify_api_key(key + "x", digest) is False
    assert verify_api_key("qg_live_other", digest) is False


def test_prefix_is_short_and_non_secret() -> None:
    key = "qg_live_abcdefghijklmnopqrstuvwxyz"
    prefix = key_prefix(key)
    assert prefix == "qg_live_abcdefgh"
    assert prefix != key
    assert key.startswith(prefix)
