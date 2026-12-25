"""The `wikianywhere` command."""

import argparse
import getpass
import logging
import os
import secrets
import sys
from collections.abc import Callable, Sequence
from contextlib import closing
from functools import partial

import uvicorn

from wikianywhere import __version__
from wikianywhere.app import build_app, close_wikis, open_wikis
from wikianywhere.auth.passwords import hash_password
from wikianywhere.auth.store import AuthStore, hash_token
from wikianywhere.config import ConfigError, Settings
from wikianywhere.engines import choose, installed
from wikianywhere.engines.base import Engine, EngineError
from wikianywhere.server import build_server

MIN_PASSWORD_LENGTH = 12


class CommandError(Exception):
    """The command can't continue. The message says what to do."""


def main(arguments: Sequence[str] | None = None) -> int:
    """Run one command and return its exit code."""
    command: Callable[[], int] = _parser().parse_args(arguments).run
    try:
        return command()
    except (CommandError, ConfigError, EngineError) as error:
        print(f"wikianywhere: {error}", file=sys.stderr)
        return 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wikianywhere",
        description="Serve your Obsidian LLM wiki to every Claude app.",
        epilog="Set it up with WIKIANYWHERE_* environment variables. See docs/configuration.md.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(required=True, metavar="COMMAND")
    for name, run, summary in (
        ("serve", _serve, "serve the wiki over HTTP, with sign-in"),
        ("stdio", _stdio, "serve the wiki to a local app over standard input and output"),
        ("init", _init, "add the wiki folders to a new or existing vault"),
        ("doctor", _doctor, "check the settings and the vault"),
        ("hash-password", _hash_password, "hash the password you will sign in with"),
        ("create-token", _create_token, "create an access token for apps without a browser"),
        ("disconnect-all", _disconnect_all, "cancel the access of every app you connected"),
    ):
        commands.add_parser(name, help=summary, description=summary).set_defaults(run=run)
    return parser


def _serve() -> int:
    settings = Settings.from_environment()
    settings.require_credentials()
    _check_ready(settings)
    print(f"wikianywhere {__version__}: add {settings.mcp_url} to Claude as a custom connector")
    # uvicorn's access log would record login links. `app` keeps a safe one instead.
    logging.basicConfig(format="%(asctime)s %(message)s")
    logging.getLogger("wikianywhere").setLevel(logging.INFO)
    uvicorn.run(
        build_app(settings),
        host=settings.host,
        port=settings.port,
        access_log=False,
        proxy_headers=False,
        server_header=False,
    )
    return 0


def _stdio() -> int:
    settings = Settings.from_environment()
    _check_ready(settings)
    wikis = open_wikis(settings)
    try:
        build_server(*wikis).run("stdio")
    finally:
        close_wikis(wikis)
    return 0


def _init() -> int:
    settings = Settings.from_environment()
    _check_apart(settings)
    if settings.wikis:
        settings.vault.mkdir(exist_ok=True)
    for wiki in open_wikis(settings):
        path = wiki.engine.wiki
        try:
            created = wiki.engine.create()
        except PermissionError as error:
            raise CommandError(
                f"can't write in {path}. Give this user write access: ID {os.geteuid()}"
            ) from error
        if created:
            print(f"The wiki is ready in {path}")
        else:
            print(f"{path} is already a wiki; nothing changed")
    return 0


def _doctor() -> int:
    settings = Settings.from_environment()
    checks: list[tuple[str, Callable[[], object]]] = [("credentials", settings.require_credentials)]
    if settings.wikis:
        checks.append(("wikis", partial(_check_apart, settings)))
    try:
        name = choose(settings.engine, list(settings.vaults.values()))
        wikis = open_wikis(settings)
        checks.append((f"engine {name}, from {installed()[name]}", lambda: None))
    except ConfigError as error:
        wikis = []
        checks.append(("engine", partial(_fail, str(error))))
    for wiki in wikis:
        engine, label = wiki.engine, f"{wiki.name}: " if settings.wikis else ""
        checks += [(f"{label}wiki", partial(_healthy, engine)), (f"{label}pages", engine.check)]
    failed = False
    for name, check in checks:
        try:
            check()
        except (CommandError, ConfigError, EngineError) as error:
            failed = True
            print(f"FAIL {name}: {error}")
        else:
            print(f"ok   {name}")
    print(f"     address for Claude: {settings.mcp_url}")
    return int(failed)


def _hash_password() -> int:
    if sys.stdin.isatty():
        password = getpass.getpass("Password: ")
        if getpass.getpass("Again: ") != password:
            raise CommandError("the passwords don't match")
    else:
        password = sys.stdin.readline().rstrip("\r\n")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise CommandError(f"use at least {MIN_PASSWORD_LENGTH} characters")
    print(hash_password(password))
    return 0


def _create_token() -> int:
    token = secrets.token_urlsafe(32)
    print(f"Token: {token}")
    print(f"WIKIANYWHERE_TOKEN_HASH: {hash_token(token)}")
    return 0


def _disconnect_all() -> int:
    with closing(AuthStore(Settings.from_environment().auth_database)) as store:
        count = store.revoke_all()
    print(f"Disconnected {count} connection(s). The static token, if any, still works.")
    return 0


def _check_ready(settings: Settings) -> None:
    _check_apart(settings)
    for path in settings.vaults.values():
        if not (path / "wiki").is_dir():
            raise CommandError(f"{path} is not a wiki yet: run `wikianywhere init` first")


def _check_apart(settings: Settings) -> None:
    """Refuse wikis that share files, because a change in one would also change another."""
    if not settings.wikis:
        return
    if (settings.vault / "wiki").exists() or (settings.vault / ".claude-obsidian.json").exists():
        raise CommandError(
            f"{settings.vault} is itself a wiki, so it can't hold others: "
            "move its files into a folder of their own, and name that folder in WIKIANYWHERE_WIKIS"
        )
    for path in settings.vaults.values():
        if path.is_symlink():
            raise CommandError(f"{path} is a symbolic link: use a real folder")


def _fail(reason: str) -> None:
    raise CommandError(reason)


def _healthy(engine: Engine) -> None:
    if notes := engine.open().notes:
        raise CommandError("; ".join(notes))
