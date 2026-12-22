"""API key generation, hashing, and constant-time verification."""

from __future__ import annotations

import hashlib
import hmac
import secrets


def generate_api_key(prefix: str = "qg_live_") -> str:
    """Return a new plaintext API key. Callers must persist only the hash."""
    return f"{prefix}{secrets.token_urlsafe(32)}"


def hash_api_key(plaintext: str) -> str:
    """SHA-256 hex digest of an API key."""
    return hashlib.sha256(plaintext.encode("utf-8")).hexdigest()


def key_prefix(plaintext: str, *, visible: int = 16) -> str:
    """Short non-secret prefix stored for operator identification."""
    if len(plaintext) <= visible:
        return plaintext
    return plaintext[:visible]


def verify_api_key(plaintext: str, expected_hash: str) -> bool:
    """Constant-time comparison of a candidate key against a stored hash."""
    candidate = hash_api_key(plaintext)
    return hmac.compare_digest(candidate, expected_hash)
