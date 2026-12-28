"""Password and recovery code hashes with scrypt, which needs no extra library."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

COST, BLOCK, PARALLEL = 2**16, 8, 1
MAX_MEMORY = 128 * 1024 * 1024
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # Without the characters easy to confuse.


def _derive(secret: str, salt: bytes, cost: int, block: int, parallel: int) -> bytes:
    return hashlib.scrypt(
        secret.encode(), salt=salt, n=cost, r=block, p=parallel, maxmem=MAX_MEMORY, dklen=32
    )


def hash_secret(secret: str) -> str:
    salt = secrets.token_bytes(16)
    key = _derive(secret, salt, COST, BLOCK, PARALLEL)
    encoded = (base64.b64encode(value).decode() for value in (salt, key))
    return "$".join(("scrypt", str(COST), str(BLOCK), str(PARALLEL), *encoded))


def verify_secret(secret: str, stored: str) -> bool:
    try:
        name, cost, block, parallel, salt, key = stored.split("$")
        expected = base64.b64decode(key)
        actual = _derive(secret, base64.b64decode(salt), int(cost), int(block), int(parallel))
    except ValueError:
        return False
    return name == "scrypt" and hmac.compare_digest(actual, expected)


def new_recovery_code() -> str:
    groups = ("".join(secrets.choice(CODE_ALPHABET) for _ in range(4)) for _ in range(4))
    return "-".join(groups)


def normalize_recovery_code(code: str) -> str:
    """Accept the code however it was typed: lower case, spaces or without hyphens."""
    plain = "".join(character for character in code.upper() if character.isalnum())
    return "-".join(plain[start : start + 4] for start in range(0, len(plain), 4))
