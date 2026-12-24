from collections.abc import Iterator
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from mcp.server.auth.provider import (
    AuthorizationParams,
    AuthorizeError,
    RegistrationError,
    TokenError,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import AnyUrl

from wikianywhere.auth.provider import READ, WRITE, OwnerProvider
from wikianywhere.auth.store import AuthStore, hash_token

CLAUDE = "https://claude.ai/api/mcp/auth_callback"
RESOURCE = "https://wiki.example.com/mcp"


class Clock:
    def __init__(self) -> None:
        self.now = 1_800_000_000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, delta: timedelta) -> None:
        self.now += delta.total_seconds()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def state(tmp_path: Path) -> Path:
    return tmp_path / "auth.sqlite3"


@pytest.fixture
def store(state: Path) -> Iterator[AuthStore]:
    with closing(AuthStore(state)) as opened:
        yield opened


@pytest.fixture
def provider(store: AuthStore, clock: Clock) -> OwnerProvider:
    return OwnerProvider(
        store,
        login_url="https://wiki.example.com/login",
        resource=RESOURCE,
        static_token_hash=hash_token("static-token"),
        clock=clock,
    )


def client(client_id: str = "claude", redirect: str = CLAUDE) -> OAuthClientInformationFull:
    return OAuthClientInformationFull(
        client_id=client_id, client_name="Claude", redirect_uris=[AnyUrl(redirect)]
    )


def params(scopes: list[str] | None = None, resource: str | None = RESOURCE) -> AuthorizationParams:
    return AuthorizationParams(
        state="xyz",
        scopes=scopes,
        code_challenge="challenge",
        redirect_uri=AnyUrl(CLAUDE),
        redirect_uri_provided_explicitly=True,
        resource=resource,
    )


async def approve(provider: OwnerProvider, *, write: bool = True) -> str:
    login = await provider.authorize(client(), params())
    [request_id] = parse_qs(urlsplit(login).query)["request"]
    answer = provider.approve(request_id, write=write)
    assert answer is not None
    [code] = parse_qs(urlsplit(answer).query)["code"]
    return code


async def sign_in(provider: OwnerProvider, *, write: bool = True) -> OAuthToken:
    await provider.register_client(client())
    code = await provider.load_authorization_code(client(), await approve(provider, write=write))
    assert code is not None
    return await provider.exchange_authorization_code(client(), code)


@pytest.mark.anyio
async def test_authorizing_sends_the_owner_to_the_login_page(provider: OwnerProvider) -> None:
    url = await provider.authorize(client(), params())

    assert url.startswith("https://wiki.example.com/login?request=")


@pytest.mark.anyio
async def test_approval_returns_to_the_client_with_its_state(provider: OwnerProvider) -> None:
    login = await provider.authorize(client(), params())
    [request_id] = parse_qs(urlsplit(login).query)["request"]

    answer = provider.approve(request_id, write=True)

    assert answer is not None
    assert answer.startswith(f"{CLAUDE}?")
    assert parse_qs(urlsplit(answer).query)["state"] == ["xyz"]


@pytest.mark.anyio
async def test_denial_returns_an_error_and_no_code(provider: OwnerProvider) -> None:
    login = await provider.authorize(client(), params())
    [request_id] = parse_qs(urlsplit(login).query)["request"]

    answer = provider.deny(request_id)

    assert answer is not None
    assert parse_qs(urlsplit(answer).query)["error"] == ["access_denied"]
    assert provider.approve(request_id, write=True) is None


@pytest.mark.anyio
async def test_a_login_request_works_once_and_expires(
    provider: OwnerProvider, clock: Clock
) -> None:
    login = await provider.authorize(client(), params())
    [first] = parse_qs(urlsplit(login).query)["request"]
    provider.approve(first, write=True)
    assert provider.approve(first, write=True) is None

    login = await provider.authorize(client(), params())
    [second] = parse_qs(urlsplit(login).query)["request"]
    clock.advance(timedelta(minutes=11))
    assert provider.approve(second, write=True) is None


@pytest.mark.anyio
async def test_signing_in_gives_a_working_token(provider: OwnerProvider) -> None:
    tokens = await sign_in(provider)

    access = await provider.load_access_token(tokens.access_token)

    assert access is not None
    assert access.scopes == [READ, WRITE]
    assert access.resource == RESOURCE


@pytest.mark.anyio
async def test_the_owner_can_grant_read_only_access(provider: OwnerProvider) -> None:
    tokens = await sign_in(provider, write=False)

    access = await provider.load_access_token(tokens.access_token)

    assert access is not None
    assert access.scopes == [READ]
    assert tokens.scope == READ


@pytest.mark.anyio
async def test_codes_work_once(provider: OwnerProvider) -> None:
    code = await approve(provider)
    loaded = await provider.load_authorization_code(client(), code)
    assert loaded is not None
    await provider.exchange_authorization_code(client(), loaded)

    assert await provider.load_authorization_code(client(), code) is None
    with pytest.raises(TokenError):
        await provider.exchange_authorization_code(client(), loaded)


@pytest.mark.anyio
async def test_codes_belong_to_one_client(provider: OwnerProvider) -> None:
    code = await approve(provider)

    assert await provider.load_authorization_code(client("other"), code) is None


@pytest.mark.anyio
async def test_access_tokens_expire(provider: OwnerProvider, clock: Clock) -> None:
    tokens = await sign_in(provider)
    clock.advance(timedelta(hours=1, seconds=1))

    assert await provider.load_access_token(tokens.access_token) is None


@pytest.mark.anyio
async def test_refreshing_rotates_both_tokens(provider: OwnerProvider) -> None:
    tokens = await sign_in(provider)
    assert tokens.refresh_token
    refresh = await provider.load_refresh_token(client(), tokens.refresh_token)
    assert refresh is not None

    renewed = await provider.exchange_refresh_token(client(), refresh, refresh.scopes)

    assert renewed.refresh_token != tokens.refresh_token
    assert await provider.load_access_token(renewed.access_token) is not None


@pytest.mark.anyio
async def test_refreshing_cannot_add_scopes(provider: OwnerProvider) -> None:
    tokens = await sign_in(provider, write=False)
    assert tokens.refresh_token
    refresh = await provider.load_refresh_token(client(), tokens.refresh_token)
    assert refresh is not None

    with pytest.raises(TokenError):
        await provider.exchange_refresh_token(client(), refresh, [READ, WRITE])


@pytest.mark.anyio
async def test_a_retry_after_a_lost_response_still_works(
    provider: OwnerProvider, clock: Clock
) -> None:
    tokens = await sign_in(provider)
    assert tokens.refresh_token
    refresh = await provider.load_refresh_token(client(), tokens.refresh_token)
    assert refresh is not None
    await provider.exchange_refresh_token(client(), refresh, refresh.scopes)
    clock.advance(timedelta(seconds=20))

    assert await provider.load_refresh_token(client(), tokens.refresh_token) is not None


@pytest.mark.anyio
async def test_reusing_an_old_refresh_token_signs_the_client_out(
    provider: OwnerProvider, clock: Clock
) -> None:
    tokens = await sign_in(provider)
    assert tokens.refresh_token
    refresh = await provider.load_refresh_token(client(), tokens.refresh_token)
    assert refresh is not None
    renewed = await provider.exchange_refresh_token(client(), refresh, refresh.scopes)
    clock.advance(timedelta(minutes=5))

    assert await provider.load_refresh_token(client(), tokens.refresh_token) is None
    assert await provider.load_access_token(renewed.access_token) is None


@pytest.mark.anyio
async def test_revoking_one_token_revokes_the_whole_grant(provider: OwnerProvider) -> None:
    tokens = await sign_in(provider)
    access = await provider.load_access_token(tokens.access_token)
    assert access is not None
    assert tokens.refresh_token

    await provider.revoke_token(access)

    assert await provider.load_access_token(tokens.access_token) is None
    assert await provider.load_refresh_token(client(), tokens.refresh_token) is None


@pytest.mark.anyio
async def test_access_and_refresh_tokens_are_not_interchangeable(provider: OwnerProvider) -> None:
    tokens = await sign_in(provider)
    assert tokens.refresh_token

    assert await provider.load_access_token(tokens.refresh_token) is None
    assert await provider.load_refresh_token(client(), tokens.access_token) is None


@pytest.mark.anyio
async def test_the_static_token_has_full_access(provider: OwnerProvider) -> None:
    access = await provider.load_access_token("static-token")

    assert access is not None
    assert access.scopes == [READ, WRITE]
    assert await provider.load_access_token("static-tokem") is None


@pytest.mark.anyio
async def test_sign_ins_survive_a_restart(
    provider: OwnerProvider, state: Path, clock: Clock
) -> None:
    tokens = await sign_in(provider)

    with closing(AuthStore(state)) as reopened:
        restarted = OwnerProvider(
            reopened, login_url="https://x/login", resource=RESOURCE, clock=clock
        )

        assert await restarted.load_access_token(tokens.access_token) is not None
        assert await restarted.get_client("claude") is not None


@pytest.mark.anyio
async def test_the_database_holds_no_usable_token(provider: OwnerProvider, state: Path) -> None:
    tokens = await sign_in(provider)
    assert tokens.refresh_token
    stored = b"".join(file.read_bytes() for file in state.parent.iterdir())

    assert tokens.access_token.encode() not in stored
    assert tokens.refresh_token.encode() not in stored
    assert state.stat().st_mode & 0o077 == 0


@pytest.mark.anyio
@pytest.mark.parametrize(
    "redirect",
    [
        "https://evil.example/callback",
        "https://claude.ai.evil.example/api/mcp/auth_callback",
        "https://claude.ai/other",
        "http://claude.ai/api/mcp/auth_callback",
        "http://localhost.evil.example/callback",
        "http://user@localhost/callback",
        "javascript:alert(1)",
    ],
)
async def test_unknown_redirects_cannot_register(provider: OwnerProvider, redirect: str) -> None:
    with pytest.raises(RegistrationError):
        await provider.register_client(client(redirect=redirect))


@pytest.mark.anyio
@pytest.mark.parametrize(
    "redirect", [CLAUDE, "http://localhost:3118/callback", "http://127.0.0.1:9/callback"]
)
async def test_claude_apps_can_register(provider: OwnerProvider, redirect: str) -> None:
    await provider.register_client(client(redirect=redirect))

    assert await provider.get_client("claude") is not None


@pytest.mark.anyio
async def test_the_owner_can_allow_another_client(store: AuthStore) -> None:
    other = "https://chat.example.org/callback"
    provider = OwnerProvider(
        store, login_url="https://x/login", resource=RESOURCE, extra_redirects=[other]
    )

    await provider.register_client(client(redirect=other))


@pytest.mark.anyio
async def test_a_token_for_another_server_is_not_issued(provider: OwnerProvider) -> None:
    with pytest.raises(AuthorizeError):
        await provider.authorize(client(), params(resource="https://other.example.com/mcp"))


@pytest.mark.anyio
async def test_unused_registrations_do_not_pile_up(provider: OwnerProvider) -> None:
    await sign_in(provider)
    for number in range(150):
        await provider.register_client(client(f"bot-{number}"))

    assert await provider.get_client("bot-0") is None
    assert await provider.get_client("bot-149") is not None
    assert await provider.get_client("claude") is not None
