"""Assemble the HTTP application: MCP endpoint, OAuth endpoints and login page."""

import logging
import threading
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager, closing
from typing import Any
from urllib.parse import quote, urlsplit

from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from wikianywhere.auth.login import LoginPage
from wikianywhere.auth.provider import READ, SCOPES, OwnerProvider
from wikianywhere.auth.store import AuthStore
from wikianywhere.config import Settings
from wikianywhere.engines import choose, load
from wikianywhere.server import build_server
from wikianywhere.wikis import Wiki

MAX_PUBLIC_BODY = 64 * 1024
MAX_LOGGED_PATH = 80

requests = logging.getLogger("wikianywhere.requests")


def build_app(settings: Settings) -> Starlette:
    """Create the application. Every MCP request needs a token."""
    settings.require_credentials()
    store = AuthStore(settings.auth_database)
    provider = OwnerProvider(
        store,
        login_url=f"{settings.public_url}/login",
        resource=settings.mcp_url,
        static_token_hash=settings.token_hash,
        extra_redirects=settings.allowed_redirects,
    )
    wikis = open_wikis(settings)
    server = build_server(
        *wikis,
        auth_provider=provider,
        auth=AuthSettings(
            issuer_url=AnyHttpUrl(settings.public_url),
            resource_server_url=AnyHttpUrl(settings.mcp_url),
            required_scopes=[READ],
            scopes_supported=SCOPES,
            validate_token_resource=True,
            client_registration_options=ClientRegistrationOptions(
                enabled=True, valid_scopes=SCOPES, default_scopes=SCOPES
            ),
            revocation_options=RevocationOptions(enabled=True),
        ),
    )
    login = LoginPage(provider, settings.password_hash)
    server.custom_route("/login", methods=["GET", "POST"])(login.__call__)
    server.custom_route("/healthz", methods=["GET"])(_health)
    local = f"127.0.0.1:{settings.port}"
    # Stateless JSON responses survive restarts and pass through tunnels unbuffered.
    app = server.streamable_http_app(
        json_response=True,
        stateless_http=True,
        host=settings.host,
        transport_security=TransportSecuritySettings(
            allowed_hosts=[urlsplit(settings.public_url).netloc, local],
            allowed_origins=[settings.public_url, "https://claude.ai"],
        ),
    )
    app.add_middleware(LimitBody)
    app.add_middleware(IgnoreFinalSlash)
    app.add_middleware(LogRequests)
    serve = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(running: Starlette) -> AsyncIterator[Any]:
        for wiki in wikis:
            threading.Thread(target=wiki.engine.warm, daemon=True).start()
        with closing(store):
            try:
                async with serve(running) as state:
                    yield state
            finally:
                close_wikis(wikis)

    app.router.lifespan_context = lifespan
    return app


def close_wikis(wikis: Sequence[Wiki]) -> None:
    """Let every engine finish. One that fails must not stop the others."""
    for wiki in wikis:
        try:
            wiki.engine.close()
        except Exception:
            requests.exception("The engine of %s did not close", wiki.engine.wiki)


def open_wikis(settings: Settings) -> list[Wiki]:
    """Open every wiki in the settings with the chosen engine, each with its own state."""
    chosen = choose(settings.engine, list(settings.vaults.values()))
    engine = load(chosen)
    return [
        Wiki(
            engine(path, settings.state_dir / "wikis" / name / chosen),
            folders=settings.folders,
            name=name,
        )
        for name, path in settings.vaults.items()
    ]


class LogRequests:
    """Log the method, path and status of each request.

    Queries, headers and bodies can hold login links, tokens and notes, so they stay out.
    """

    def __init__(self, app: ASGIApp) -> None:
        """Observe `app`."""
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Log the answer when it starts, except to health checks."""

        async def observe(message: Message) -> None:
            if message["type"] == "http.response.start":
                path = quote(scope["path"][:MAX_LOGGED_PATH], safe="/.-_")[:MAX_LOGGED_PATH]
                requests.info("%s %s %s", scope["method"], path, message["status"])
            await send(message)

        quiet = scope["type"] != "http" or scope["path"] == "/healthz"
        await self._app(scope, receive, send if quiet else observe)


class IgnoreFinalSlash:
    """Treat `/mcp/` as `/mcp`.

    The framework would redirect to an http address, because the tunnel or proxy ends HTTPS.
    """

    def __init__(self, app: ASGIApp) -> None:
        """Wrap `app`."""
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pass the request on under the address without the slash."""
        if scope["type"] == "http" and scope["path"].rstrip("/"):
            path = scope["path"].rstrip("/")
            scope = {**scope, "path": path, "raw_path": path.encode()}
        await self._app(scope, receive, send)


class LimitBody:
    """Refuse large requests to the pages that work without a token.

    The SDK already limits the MCP endpoint, which needs room for whole notes.
    """

    def __init__(self, app: ASGIApp) -> None:
        """Protect `app`."""
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Count the bytes as they arrive, whatever the headers claim."""
        if scope["type"] != "http" or scope["path"] == "/mcp":
            await self._app(scope, receive, send)
            return
        chunks: list[bytes] = []
        more, size = True, 0
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunks.append(message.get("body", b""))
            size += len(chunks[-1])
            more = message.get("more_body", False)
            if size > MAX_PUBLIC_BODY:
                refusal = PlainTextResponse("request too large", 413, {"Connection": "close"})
                await refusal(scope, receive, send)
                return
        body = iter([{"type": "http.request", "body": b"".join(chunks), "more_body": False}])

        async def replay() -> Message:
            return next(body, None) or await receive()

        await self._app(scope, replay, send)


async def _health(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})
