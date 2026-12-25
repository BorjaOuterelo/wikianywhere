import base64
import hashlib
import json
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from starlette.testclient import TestClient

from tests.web.conftest import PASSWORD, TOKEN, Running
from wikianywhere.app import build_app
from wikianywhere.config import Settings
from wikianywhere.engines.plain import PlainEngine
from wikianywhere.server import TOOL_NAMES

CALLBACK = "https://claude.ai/api/mcp/auth_callback"
VERIFIER = "a" * 64


def register(app: Running, **overrides: Any) -> httpx2.Response:
    metadata = {
        "client_name": "Claude",
        "redirect_uris": [CALLBACK],
        "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
    }
    return app.http.post("/register", json={**metadata, **overrides})


def start_login(app: Running, redirect: str = CALLBACK, **registration: Any) -> tuple[str, str]:
    """Return the client ID and the address of the login page."""
    client_id = register(app, **registration).json()["client_id"]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).rstrip(b"=")
    response = app.http.get(
        "/authorize",
        params={
            "client_id": client_id,
            "redirect_uri": redirect,
            "response_type": "code",
            "code_challenge": challenge.decode(),
            "code_challenge_method": "S256",
            "resource": f"{app.url}/mcp",
            "state": "xyz",
        },
    )
    assert response.status_code == 302, response.text
    return client_id, response.headers["location"]


def submit(app: Running, login: str, **form: str) -> httpx2.Response:
    fields = {"password": PASSWORD, "access": "write", "decision": "allow"}
    return app.http.post(login, data={**fields, **form})


def sign_in(app: Running, **form: str) -> dict[str, Any]:
    client_id, login = start_login(app)
    response = submit(app, login, **form)
    assert response.status_code == 303, response.text
    [code] = parse_qs(urlsplit(response.headers["location"]).query)["code"]
    tokens: dict[str, Any] = app.http.post(
        "/token",
        data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": code,
            "code_verifier": VERIFIER,
            "redirect_uri": CALLBACK,
        },
    ).json()
    return tokens


@asynccontextmanager
async def connect(app: Running, token: str) -> AsyncIterator[Client]:
    async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as http:
        transport = streamable_http_client(f"{app.url}/mcp", http_client=http)
        async with Client(transport) as client:
            yield client


def test_health_check_is_public_and_says_nothing_private(app: Running) -> None:
    response = app.http.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_mcp_requires_sign_in_and_says_where(app: Running) -> None:
    response = app.http.post("/mcp", json={})

    assert response.status_code == 401
    match = re.search(r'resource_metadata="([^"]+)"', response.headers["www-authenticate"])
    assert match
    metadata = app.http.get(match[1]).json()
    assert metadata["resource"] == f"{app.url}/mcp"
    assert set(metadata["scopes_supported"]) == {"wiki:read", "wiki:write"}


def test_a_wrong_token_is_refused(app: Running) -> None:
    response = app.http.post("/mcp", json={}, headers={"Authorization": "Bearer wrong"})

    assert response.status_code == 401


@pytest.mark.anyio
async def test_claude_can_sign_in_and_use_the_tools(app: Running) -> None:
    tokens = sign_in(app)

    async with connect(app, tokens["access_token"]) as client:
        names = {tool.name for tool in (await client.list_tools()).tools}
        overview = await client.call_tool("open_wiki", {})

    assert set(TOOL_NAMES) - {"undo_change"} <= names
    assert overview.structured_content
    assert overview.structured_content["notes"] == []


@pytest.mark.anyio
async def test_a_read_only_sign_in_cannot_write(app: Running) -> None:
    tokens = sign_in(app, access="read")

    async with connect(app, tokens["access_token"]) as client:
        assert not (await client.call_tool("read_pages", {"paths": ["wiki/index.md"]})).is_error
        refused = await client.call_tool("apply_change", {"change_id": "x"})

    assert refused.is_error
    assert "read-only" in str(refused.content)


@pytest.mark.anyio
async def test_the_static_token_works(app: Running) -> None:
    async with connect(app, TOKEN) as client:
        assert (await client.list_tools()).tools


def test_skills_are_advertised_to_claude(app: Running) -> None:
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "server/discover",
        "params": {
            "_meta": {
                "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                "io.modelcontextprotocol/clientInfo": {"name": "test", "version": "1"},
                "io.modelcontextprotocol/clientCapabilities": {},
            }
        },
    }
    response = app.http.post(
        "/mcp",
        json=body,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": "2026-07-28",
            "Mcp-Method": "server/discover",
        },
    )

    assert response.status_code == 200, response.text
    capabilities = json.loads(response.text)["result"]["capabilities"]
    assert "io.modelcontextprotocol/skills" in capabilities["extensions"]


def test_the_login_page_shows_who_is_asking(app: Running) -> None:
    _, login = start_login(app, client_name="<script>alert(1)</script>")

    page = app.http.get(login)

    assert page.status_code == 200
    assert "claude.ai" in page.text
    assert "<script>" not in page.text
    assert "&lt;script&gt;" in page.text


def test_the_login_page_cannot_be_framed_cached_or_scripted(app: Running) -> None:
    _, login = start_login(app)

    headers = app.http.get(login).headers

    policy = headers["content-security-policy"]
    assert "frame-ancestors 'none'" in policy
    assert "default-src 'none'" in policy
    assert "form-action 'self' https://claude.ai" in policy
    assert headers["cache-control"] == "no-store"
    assert headers["referrer-policy"] == "no-referrer"


def test_a_wrong_password_gives_no_code(app: Running) -> None:
    _, login = start_login(app)

    response = submit(app, login, password="wrong")

    assert response.status_code == 403
    assert "location" not in response.headers
    assert submit(app, login).status_code == 303


def test_denying_needs_no_password(app: Running) -> None:
    _, login = start_login(app)

    response = submit(app, login, decision="deny", password="")

    assert "error=access_denied" in response.headers["location"]


def test_guessing_is_slowed_down(app: Running) -> None:
    _, login = start_login(app)
    for _ in range(5):
        submit(app, login, password="wrong")

    response = submit(app, login)

    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0


@pytest.mark.parametrize("query", ["", "?request=unknown"])
def test_an_unknown_login_request_is_explained(app: Running, query: str) -> None:
    response = app.http.get(f"/login{query}")

    assert response.status_code == 400
    assert "Connect" in response.text


def test_other_sites_cannot_register(app: Running) -> None:
    response = register(app, redirect_uris=["https://evil.example/callback"])

    assert response.status_code == 400
    assert response.json()["error"] == "invalid_redirect_uri"


def test_requests_for_another_host_are_refused(app: Running) -> None:
    response = app.http.post(
        "/mcp",
        json={},
        headers={"Authorization": f"Bearer {TOKEN}", "Host": "evil.example"},
    )

    assert response.status_code == 421


@pytest.mark.parametrize("path", ["/login?request=x", "/register", "/token", "/revoke"])
@pytest.mark.parametrize("chunked", [False, True])
def test_strangers_cannot_send_large_bodies(app: Running, path: str, *, chunked: bool) -> None:
    body = b"a" * 200_000
    headers = {"Content-Type": "application/x-www-form-urlencoded"}

    response = app.http.post(path, content=iter([body]) if chunked else body, headers=headers)

    assert response.status_code == 413


@pytest.mark.anyio
async def test_large_changes_still_fit(app: Running) -> None:
    change = {
        "operation": "lint-fix",
        "title": "A big page",
        "files": [{"path": "wiki/big.md", "content": "word " * 100_000}],
    }

    async with connect(app, TOKEN) as client:
        result = await client.call_tool("preview_change", {"change": change})

    assert not result.is_error, result.content


def test_the_login_page_warns_about_programs_on_this_computer(app: Running) -> None:
    local = "http://localhost:4321/callback"
    _, login = start_login(app, redirect=local, redirect_uris=[local])
    _, normal = start_login(app)

    assert "program on this computer" in app.http.get(login).text
    assert "program on this computer" not in app.http.get(normal).text


def test_a_final_slash_reaches_the_same_place(app: Running) -> None:
    with_slash = app.http.post("/mcp/", json={}, follow_redirects=False)

    assert with_slash.status_code == 401
    assert with_slash.headers == app.http.post("/mcp", json={}).headers | {
        "date": with_slash.headers["date"]
    }


def test_requests_are_logged_without_secrets(
    app: Running, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO", logger="wikianywhere.requests")

    tokens = sign_in(app)
    app.http.post("/mcp", json={}, headers={"Authorization": f"Bearer {tokens['access_token']}"})
    app.http.get("/healthz")
    app.http.get("/no%0Apage" + "x" * 500)

    lines = [record.getMessage() for record in caplog.records]
    assert lines[:4] == [
        "POST /register 201",
        "GET /authorize 302",
        "POST /login 303",
        "POST /token 200",
    ]
    assert lines[4].startswith("POST /mcp 4")
    assert len(lines) == 6
    assert "\n" not in lines[5]
    assert len(lines[5]) < 120


def test_engines_finish_when_the_server_stops(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    closed: list[Path] = []

    def close(engine: PlainEngine) -> None:
        closed.append(engine.wiki)
        raise OSError("the disk is gone")

    monkeypatch.setattr(PlainEngine, "close", close)
    (tmp_path / "bikes").mkdir()
    (tmp_path / "home").mkdir()
    settings = Settings.from_environment(
        {
            "WIKIANYWHERE_VAULT": str(tmp_path),
            "WIKIANYWHERE_WIKIS": "bikes,home",
            "WIKIANYWHERE_STATE_DIR": str(tmp_path / "state"),
            "WIKIANYWHERE_TOKEN_HASH": "a" * 64,
        }
    )

    with TestClient(build_app(settings)):
        assert closed == []

    assert closed == [tmp_path / "bikes", tmp_path / "home"]
