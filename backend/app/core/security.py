"""Password hashing and verification using Argon2id (RFC 9106 / PHC format).

Uses `cryptography`'s native Argon2id KDF with OWASP-aligned parameters tuned
safely for modest server RAM (19 MiB per hash, 2 iterations, 1 lane).
Output strings follow the standard PHC format so they remain interoperable:
`$argon2id$v=19$m=19456,t=2,p=1$<salt_b64>$<hash_b64>`
"""

import base64
import hmac
import secrets

from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

ARGON2_MEMORY_COST_KIB = 19_456  # 19 MiB (OWASP minimum recommended for Argon2id)
ARGON2_ITERATIONS = 2
ARGON2_LANES = 1
ARGON2_SALT_BYTES = 16
ARGON2_HASH_BYTES = 32


def _b64encode_nopad(data: bytes) -> str:
    return base64.b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode_nopad(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.b64decode((text + padding).encode("ascii"))


def _derive_argon2id(
    password: str,
    *,
    salt: bytes,
    length: int,
    iterations: int,
    lanes: int,
    memory_cost: int,
) -> bytes:
    kdf = Argon2id(
        salt=salt,
        length=length,
        iterations=iterations,
        lanes=lanes,
        memory_cost=memory_cost,
    )
    return kdf.derive(password.encode("utf-8"))


def hash_password(password: str) -> str:
    """Hash a plaintext password with a random salt using Argon2id."""
    if not password:
        raise ValueError("Password must not be empty.")
    salt = secrets.token_bytes(ARGON2_SALT_BYTES)
    digest = _derive_argon2id(
        password,
        salt=salt,
        length=ARGON2_HASH_BYTES,
        iterations=ARGON2_ITERATIONS,
        lanes=ARGON2_LANES,
        memory_cost=ARGON2_MEMORY_COST_KIB,
    )
    return (
        f"$argon2id$v=19$m={ARGON2_MEMORY_COST_KIB},t={ARGON2_ITERATIONS},p={ARGON2_LANES}"
        f"${_b64encode_nopad(salt)}${_b64encode_nopad(digest)}"
    )


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2id PHC hash."""
    if not password or not stored_hash:
        return False
    try:
        parts = stored_hash.split("$")
        if len(parts) != 6 or parts[0] != "" or parts[1] != "argon2id" or parts[2] != "v=19":
            return False

        params: dict[str, int] = {}
        for pair in parts[3].split(","):
            key, val = pair.split("=", 1)
            params[key] = int(val)

        memory_cost = params["m"]
        iterations = params["t"]
        lanes = params["p"]
        salt = _b64decode_nopad(parts[4])
        expected = _b64decode_nopad(parts[5])
        if memory_cost < 8 or iterations < 1 or lanes < 1 or not salt or not expected:
            return False

        candidate = _derive_argon2id(
            password,
            salt=salt,
            length=len(expected),
            iterations=iterations,
            lanes=lanes,
            memory_cost=memory_cost,
        )
        return hmac.compare_digest(candidate, expected)
    except Exception:
        return False


# Precomputed dummy hash used when verifying against non-existent emails
# to keep response timing consistent against basic account enumeration.
DUMMY_PASSWORD_HASH = hash_password("soulconnect-dummy-timing-guard")
