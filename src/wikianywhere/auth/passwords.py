"""Hash and check the owner's password with scrypt."""

import base64
import hashlib
import hmac
import secrets

# OWASP's recommended scrypt cost: 128 MiB and roughly a tenth of a second.
_N, _R, _P = 2**17, 8, 1
_MAX_MEMORY = 256 * 1024 * 1024
_FIELDS = 6


class PasswordHashError(ValueError):
    """The configured hash is not one that `wikianywhere hash-password` made."""


def hash_password(password: str) -> str:
    """Return a salted hash that is safe to paste into an .env file."""
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, _N, _R, _P)
    return ":".join(["scrypt", str(_N), str(_R), str(_P), _encode(salt), _encode(digest)])


def verify_password(password: str, stored: str) -> bool:
    """Check `password` in constant time."""
    n, r, p, salt, expected = parse_hash(stored)
    return hmac.compare_digest(_scrypt(password, salt, n, r, p), expected)


def parse_hash(stored: str) -> tuple[int, int, int, bytes, bytes]:
    """Split a stored hash into its cost, salt and digest."""
    fields = stored.split(":")
    if len(fields) != _FIELDS or fields[0] != "scrypt":
        raise PasswordHashError("not a password hash: create one with `wikianywhere hash-password`")
    try:
        n, r, p = (int(value) for value in fields[1:4])
        salt, digest = (base64.urlsafe_b64decode(value) for value in fields[4:])
    except ValueError as error:
        raise PasswordHashError("the password hash is damaged") from error
    return n, r, p, salt, digest


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=_MAX_MEMORY)


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode()
