"""Keep registered clients and token hashes in a small SQLite file."""

import hashlib
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

_SCHEMA = """
CREATE TABLE IF NOT EXISTS clients (
    id TEXT PRIMARY KEY,
    metadata TEXT NOT NULL,
    created_at REAL NOT NULL
) STRICT;
CREATE TABLE IF NOT EXISTS tokens (
    hash TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('access', 'refresh')),
    grant_id TEXT NOT NULL,
    client_id TEXT NOT NULL,
    scopes TEXT NOT NULL,
    expires_at REAL NOT NULL,
    used_at REAL
) STRICT;
CREATE INDEX IF NOT EXISTS tokens_by_grant ON tokens (grant_id);
"""

TokenKind = Literal["access", "refresh"]


def hash_token(token: str) -> str:
    """Hash a random token. Tokens have enough entropy that a fast hash is safe."""
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class StoredToken:
    """What we remember about a token we issued."""

    kind: TokenKind
    grant_id: str
    client_id: str
    scopes: list[str]
    expires_at: float
    used_at: float | None = None


class AuthStore:
    """Durable sign-in state, readable only by the server's user."""

    def __init__(self, path: Path) -> None:
        """Open or create the database at `path`."""
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
        path.chmod(0o600)
        self._database = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self._database.executescript(_SCHEMA)

    def close(self) -> None:
        """Close the database."""
        self._database.close()

    def save_client(self, client_id: str, metadata: str, now: float) -> None:
        """Store a registration."""
        self._database.execute(
            "INSERT OR REPLACE INTO clients VALUES (?, ?, ?)", (client_id, metadata, now)
        )

    def client(self, client_id: str) -> str | None:
        """Return a registration's metadata."""
        row = self._database.execute(
            "SELECT metadata FROM clients WHERE id = ?", (client_id,)
        ).fetchone()
        return str(row[0]) if row else None

    def prune_clients(self, keep: int) -> None:
        """Forget the oldest clients that never signed in, keeping the newest `keep`."""
        self._database.execute(
            """
            DELETE FROM clients WHERE id IN (
                SELECT id FROM clients
                WHERE id NOT IN (SELECT client_id FROM tokens)
                ORDER BY created_at DESC, rowid DESC
                LIMIT -1 OFFSET ?
            )
            """,
            (keep,),
        )

    def save_token(self, token: str, record: StoredToken) -> None:
        """Store the hash of a new token."""
        self._database.execute(
            "INSERT INTO tokens VALUES (?, ?, ?, ?, ?, ?, NULL)",
            (
                hash_token(token),
                record.kind,
                record.grant_id,
                record.client_id,
                " ".join(record.scopes),
                record.expires_at,
            ),
        )

    def token(self, token: str, kind: TokenKind) -> StoredToken | None:
        """Look up a token of the given kind."""
        row = self._database.execute(
            """
            SELECT grant_id, client_id, scopes, expires_at, used_at
            FROM tokens WHERE hash = ? AND kind = ?
            """,
            (hash_token(token), kind),
        ).fetchone()
        if row is None:
            return None
        return StoredToken(kind, row[0], row[1], row[2].split(), row[3], row[4])

    def mark_used(self, token: str, now: float) -> None:
        """Remember when a refresh token was first exchanged."""
        self._database.execute(
            "UPDATE tokens SET used_at = coalesce(used_at, ?) WHERE hash = ?",
            (now, hash_token(token)),
        )

    def revoke_grant(self, grant_id: str) -> None:
        """Delete every token that came from one sign-in."""
        self._database.execute("DELETE FROM tokens WHERE grant_id = ?", (grant_id,))

    def revoke_all(self) -> int:
        """Delete every token and return how many grants ended."""
        [(grants,)] = self._database.execute("SELECT COUNT(DISTINCT grant_id) FROM tokens")
        self._database.execute("DELETE FROM tokens")
        return int(grants)

    def prune_tokens(self, now: float) -> None:
        """Delete expired tokens."""
        self._database.execute("DELETE FROM tokens WHERE expires_at < ?", (now,))
