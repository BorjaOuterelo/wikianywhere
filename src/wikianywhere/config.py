"""Read settings from the environment and refuse unsafe ones."""

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Self
from urllib.parse import urlsplit

from wikianywhere.auth.passwords import PasswordHashError, parse_hash

PREFIX = "WIKIANYWHERE_"
_SECRETS = ("PASSWORD_HASH", "TOKEN_HASH")
_KNOWN = {
    "VAULT",
    "WIKIS",
    "ENGINE",
    "STATE_DIR",
    "HOST",
    "PORT",
    "PUBLIC_URL",
    "FOLDERS",
    "ALLOWED_REDIRECTS",
    *_SECRETS,
    *(f"{name}_FILE" for name in _SECRETS),
}
_LOOPBACK = {"localhost", "127.0.0.1", "::1"}
_MAX_PORT = 65535


class ConfigError(ValueError):
    """A setting is missing or unsafe. The message names it."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Settings:
    """Validated server settings."""

    vault: Path
    wikis: tuple[str, ...]
    engine: str | None  # None: the one that fits the wikis
    state_dir: Path
    host: str
    port: int
    public_url: str
    folders: tuple[str, ...] | None  # None: whatever the engine shares
    allowed_redirects: tuple[str, ...]
    password_hash: str | None = field(repr=False)
    token_hash: str | None = field(repr=False)

    @classmethod
    def from_environment(cls, environment: Mapping[str, str] | None = None) -> Self:
        """Build settings from `WIKIANYWHERE_*` variables."""
        source = os.environ if environment is None else environment
        values = {
            name.removeprefix(PREFIX): value.strip()
            for name, value in source.items()
            if name.startswith(PREFIX) and value.strip()
        }
        if unknown := sorted(values.keys() - _KNOWN):
            raise ConfigError(f"unknown setting: {', '.join(PREFIX + name for name in unknown)}")
        host, port = values.get("HOST", "127.0.0.1"), _port(values.get("PORT", "8765"))
        return cls(
            vault=Path(values.get("VAULT", "vault")).expanduser().absolute(),
            wikis=_wikis(values.get("WIKIS")),
            engine=values.get("ENGINE"),
            state_dir=Path(values.get("STATE_DIR", "state")).expanduser().absolute(),
            host=host,
            port=port,
            public_url=_public_url(values.get("PUBLIC_URL", f"http://127.0.0.1:{port}")),
            folders=_folders(values.get("FOLDERS")),
            allowed_redirects=tuple(_split(values.get("ALLOWED_REDIRECTS", ""))),
            password_hash=_password_hash(_secret(values, "PASSWORD_HASH")),
            token_hash=_token_hash(_secret(values, "TOKEN_HASH")),
        )

    @property
    def vaults(self) -> dict[str, Path]:
        """Every vault to serve, by name. Several wikis are folders inside `vault`."""
        if not self.wikis:
            return {"vault": self.vault}
        return {name: self.vault / name for name in self.wikis}

    @property
    def mcp_url(self) -> str:
        """The address people paste into Claude."""
        return f"{self.public_url}/mcp"

    @property
    def auth_database(self) -> Path:
        """Where sign-ins are stored."""
        return self.state_dir / "auth.sqlite3"

    def require_credentials(self) -> None:
        """Refuse to serve HTTP without a way to sign in."""
        if not self.password_hash and not self.token_hash:
            raise ConfigError(
                "set WIKIANYWHERE_PASSWORD_HASH (create it with `wikianywhere hash-password`) "
                "or WIKIANYWHERE_TOKEN_HASH (create it with `wikianywhere create-token`)"
            )


def _split(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def _port(value: str) -> int:
    if not value.isdecimal() or not 0 < int(value) <= _MAX_PORT:
        raise ConfigError(f"WIKIANYWHERE_PORT must be between 1 and {_MAX_PORT}")
    return int(value)


def _public_url(value: str) -> str:
    parts = urlsplit(value)
    secure = parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in _LOOPBACK)
    if not secure or not parts.hostname or parts.path.strip("/") or parts.query or parts.fragment:
        raise ConfigError("WIKIANYWHERE_PUBLIC_URL must be an https:// address without a path")
    return value.rstrip("/")


def _folders(value: str | None) -> tuple[str, ...] | None:
    if value is None:
        return None
    folders = tuple(_split(value))
    valid = all("/" not in name and (name == ".raw" or name[0] != ".") for name in folders)
    if not valid or "wiki" not in folders:
        raise ConfigError(
            "WIKIANYWHERE_FOLDERS must list top-level folders, include wiki "
            "and hide other dot folders"
        )
    return folders


def _wikis(value: str | None) -> tuple[str, ...]:
    if value is None:
        return ()
    names = tuple(_split(value))
    # Some disks don't tell capitals apart, so two such names could be one folder.
    different = len({name.casefold() for name in names}) == len(names)
    if not names or not different or not all(re.fullmatch(r"\w[\w-]*", name) for name in names):
        raise ConfigError(
            "WIKIANYWHERE_WIKIS must list different folder names, separated by commas. "
            "Use letters, digits, - and _"
        )
    return names


def _secret(values: Mapping[str, str], name: str) -> str | None:
    path = values.get(f"{name}_FILE")
    if path is None:
        return values.get(name)
    try:
        return Path(path).read_text("utf-8").strip()
    except OSError as error:
        raise ConfigError(f"{PREFIX}{name}_FILE can't be read: {error.strerror}") from error


def _password_hash(value: str | None) -> str | None:
    try:
        if value:
            parse_hash(value)
    except PasswordHashError as error:
        raise ConfigError(f"WIKIANYWHERE_PASSWORD_HASH: {error}") from error
    return value


def _token_hash(value: str | None) -> str | None:
    if value and not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ConfigError(
            "WIKIANYWHERE_TOKEN_HASH is not a token hash: "
            "create one with `wikianywhere create-token`"
        )
    return value
