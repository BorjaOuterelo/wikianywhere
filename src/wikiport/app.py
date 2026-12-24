"""Assemble the HTTP application: MCP endpoint, OAuth endpoints and login page."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, closing
from typing import Any
from urllib.parse import urlsplit

from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse

from wikiport.auth.login import LoginPage
from wikiport.auth.provider import READ, SCOPES, OwnerProvider
from wikiport.auth.store import AuthStore
from wikiport.config import Settings
from wikiport.core import Core
from wikiport.server import build_server
from wikiport.vault import Vault


def build_app(settings: Settings) -> Starlette:
    """Create the application. Every MCP request needs a token."""
    settings.require_credentials()
    settings.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    store = AuthStore(settings.state_dir / "auth.sqlite3")
    provider = OwnerProvider(
        store,
        login_url=f"{settings.public_url}/login",
        resource=settings.mcp_url,
        static_token_hash=settings.token_hash,
        extra_redirects=settings.allowed_redirects,
    )
    server = build_server(
        Core(settings.vault),
        Vault(settings.vault, folders=settings.folders),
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
    serve = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(running: Starlette) -> AsyncIterator[Any]:
        with closing(store):
            async with serve(running) as state:
                yield state

    app.router.lifespan_context = lifespan
    return app


async def _health(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})
