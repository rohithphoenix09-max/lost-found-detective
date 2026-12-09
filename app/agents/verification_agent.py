"""Verification Agent hashes secret clues and checks a user's submitted answer."""
import hashlib
import hmac
import os
import re


def _key() -> bytes:
    value = os.getenv("APP_SECRET_KEY", "")
    if len(value) < 32 or value.casefold().startswith("replace-with"):
        raise RuntimeError("APP_SECRET_KEY must be set to at least 32 characters")
    return value.encode()


def digest(answer: str) -> str:
    normalized = re.sub(r"\s+", " ", answer.casefold()).strip()
    return hmac.new(_key(), normalized.encode(), hashlib.sha256).hexdigest()


def verify(answer: str, expected_digest: str) -> bool:
    return hmac.compare_digest(digest(answer), expected_digest)


def status() -> str:
    return "ready"
