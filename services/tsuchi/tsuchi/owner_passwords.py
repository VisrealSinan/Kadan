"""Stdlib scrypt password hashing and verification for Kadan owner login."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

from .config import StorageError

SCRYPT_SCHEME = "scrypt"
SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
SCRYPT_SALT_BYTES = 16
SCRYPT_MAXMEM = 64 * 1024 * 1024

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 1024


def validate_password_policy(password: str) -> None:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        raise StorageError(
            f"Use a password that is at least {MIN_PASSWORD_LENGTH} characters long.",
            422,
            "password_too_short",
        )
    if not password.strip():
        raise StorageError(
            "Password cannot be only spaces.",
            422,
            "password_blank",
        )
    if len(password) > MAX_PASSWORD_LENGTH:
        raise StorageError(
            f"Password cannot be longer than {MAX_PASSWORD_LENGTH} characters.",
            422,
            "password_too_long",
        )


def _b64_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def hash_password(password: str) -> str:
    validate_password_policy(password)
    salt = secrets.token_bytes(SCRYPT_SALT_BYTES)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        maxmem=SCRYPT_MAXMEM,
        dklen=SCRYPT_DKLEN,
    )
    return (
        f"{SCRYPT_SCHEME}${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}$"
        f"{_b64_encode(salt)}${_b64_encode(dk)}"
    )


def verify_password(password: str, stored_hash: str) -> bool:
    if not password or not stored_hash or len(password) > MAX_PASSWORD_LENGTH:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 6 or parts[0] != SCRYPT_SCHEME:
        return False
    try:
        n = int(parts[1])
        r = int(parts[2])
        p = int(parts[3])
        salt = _b64_decode(parts[4])
        expected_dk = _b64_decode(parts[5])
    except (ValueError, TypeError):
        return False
    if (
        n < 2
        or (n & (n - 1)) != 0
        or r < 1
        or p < 1
        or len(salt) < 8
        or len(expected_dk) < 16
    ):
        return False
    try:
        actual_dk = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            maxmem=SCRYPT_MAXMEM,
            dklen=len(expected_dk),
        )
    except ValueError:
        return False
    return hmac.compare_digest(actual_dk, expected_dk)
