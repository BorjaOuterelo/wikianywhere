"""The OAuth rules behind the SDK's protocol endpoints, for a single owner."""

import hmac
import secrets
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from urllib.parse import urlsplit

from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    OAuthAuthorizationServerProvider,
    RefreshToken,
    RegistrationError,
    TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken

from wikiport.auth.store import AuthStore, StoredToken, TokenKind, hash_token

READ = "wiki:read"
WRITE = "wiki:write"
SCOPES = [READ, WRITE]

ACCESS_SECONDS = 60 * 60
REFRESH_SECONDS = 60 * 24 * 60 * 60
CODE_SECONDS = 60
LOGIN_SECONDS = 10 * 60
REUSE_GRACE_SECONDS = 60
MAX_IDLE_CLIENTS = 100
MAX_LOGINS = 100

CLAUDE_REDIRECT = "https://claude.ai/api/mcp/auth_callback"
_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "[::1]"}
_OWNER = "owner"


@dataclass(frozen=True, slots=True)
class LoginRequest:
    """A client waiting for the owner's decision."""

    client: OAuthClientInformationFull
    params: AuthorizationParams
    expires_at: float


class OwnerProvider(OAuthAuthorizationServerProvider[AuthorizationCode, RefreshToken, AccessToken]):
    """Issue tokens after the owner approves a client on the login page."""

    def __init__(  # noqa: PLR0913 - every setting is independent and named
        self,
        store: AuthStore,
        *,
        login_url: str,
        resource: str,
        static_token_hash: str | None = None,
        extra_redirects: Sequence[str] = (),
        clock: Callable[[], float] = time.time,
    ) -> None:
        """Issue tokens for `resource`, keeping them in `store`."""
        self._store = store
        self._login_url = login_url
        self._resource = resource
        self._static_token_hash = static_token_hash
        self._redirects = {CLAUDE_REDIRECT, *extra_redirects}
        self._clock = clock
        self._logins: dict[str, LoginRequest] = {}
        self._codes: dict[str, AuthorizationCode] = {}

    # Decisions made on the login page

    def login_request(self, request_id: str) -> LoginRequest | None:
        """Return a pending request that hasn't expired."""
        request = self._logins.get(request_id)
        return request if request and request.expires_at > self._clock() else None

    def approve(self, request_id: str, *, write: bool) -> str | None:
        """Grant access and return the address that carries the code to the client."""
        request = self.login_request(request_id)
        if request is None:
            return None
        del self._logins[request_id]
        requested = request.params.scopes or SCOPES
        code = secrets.token_urlsafe(32)
        self._codes[code] = AuthorizationCode(
            code=code,
            client_id=request.client.client_id,
            scopes=[scope for scope in requested if write or scope != WRITE],
            expires_at=self._clock() + CODE_SECONDS,
            code_challenge=request.params.code_challenge,
            redirect_uri=request.params.redirect_uri,
            redirect_uri_provided_explicitly=request.params.redirect_uri_provided_explicitly,
            resource=self._resource,
            subject=_OWNER,
        )
        return self._answer(request, code=code)

    def deny(self, request_id: str) -> str | None:
        """Refuse access and return the address that tells the client."""
        request = self._logins.pop(request_id, None)
        return self._answer(request, error="access_denied") if request else None

    # Called by the SDK's protocol endpoints

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        """Return a registered client."""
        metadata = self._store.client(client_id)
        return OAuthClientInformationFull.model_validate_json(metadata) if metadata else None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        """Register a client whose redirects all lead to a known app."""
        redirects = [str(uri) for uri in client_info.redirect_uris or []]
        if not redirects or not all(self._redirect_allowed(uri) for uri in redirects):
            raise RegistrationError(
                "invalid_redirect_uri", "this redirect address is not on the server's allow list"
            )
        client_info.scope = " ".join(SCOPES)
        now = self._clock()
        self._store.save_client(client_info.client_id, client_info.model_dump_json(), now)
        self._store.prune_clients(MAX_IDLE_CLIENTS)

    async def authorize(
        self, client: OAuthClientInformationFull, params: AuthorizationParams
    ) -> str:
        """Hold the request and send the owner to the login page."""
        if params.resource is not None and params.resource.rstrip("/") != self._resource:
            raise AuthorizeError("invalid_target", "this server only issues tokens for itself")
        now = self._clock()
        self._logins = {key: login for key, login in self._logins.items() if login.expires_at > now}
        while len(self._logins) >= MAX_LOGINS:
            del self._logins[next(iter(self._logins))]
        request_id = secrets.token_urlsafe(32)
        self._logins[request_id] = LoginRequest(client, params, now + LOGIN_SECONDS)
        return construct_redirect_uri(self._login_url, request=request_id)

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> AuthorizationCode | None:
        """Return a code that belongs to this client and hasn't expired."""
        code = self._codes.get(authorization_code)
        if code is None or code.client_id != client.client_id or code.expires_at < self._clock():
            return None
        return code

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode
    ) -> OAuthToken:
        """Trade a code for the first pair of tokens. A code works once."""
        if self._codes.pop(authorization_code.code, None) is None:
            raise TokenError("invalid_grant", "the code was already used")
        self._store.prune_tokens(self._clock())
        return self._issue(secrets.token_hex(16), client.client_id, authorization_code.scopes)

    async def load_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: str
    ) -> RefreshToken | None:
        """Return a usable refresh token; treat late reuse as theft."""
        stored = self._store.token(refresh_token, "refresh")
        now = self._clock()
        if stored is None or stored.client_id != client.client_id or stored.expires_at < now:
            return None
        # A client that lost our answer retries at once. Anyone later holds a stolen copy.
        if stored.used_at is not None and now - stored.used_at > REUSE_GRACE_SECONDS:
            self._store.revoke_grant(stored.grant_id)
            return None
        return RefreshToken(
            token=refresh_token,
            client_id=stored.client_id,
            scopes=stored.scopes,
            expires_at=int(stored.expires_at),
            resource=self._resource,
            subject=_OWNER,
        )

    async def exchange_refresh_token(
        self,
        client: OAuthClientInformationFull,
        refresh_token: RefreshToken,
        scopes: list[str],
    ) -> OAuthToken:
        """Trade a refresh token for a new pair."""
        stored = self._store.token(refresh_token.token, "refresh")
        if stored is None:
            raise TokenError("invalid_grant", "the refresh token is no longer valid")
        if not set(scopes) <= set(stored.scopes):
            raise TokenError("invalid_scope", "a refresh can't add access")
        self._store.mark_used(refresh_token.token, self._clock())
        return self._issue(stored.grant_id, client.client_id, scopes or stored.scopes)

    async def load_access_token(self, token: str) -> AccessToken | None:
        """Check a bearer token."""
        static = self._static_token_hash
        if static and hmac.compare_digest(hash_token(token), static):
            return self._access_token(token, "static-token", SCOPES, None)
        stored = self._store.token(token, "access")
        if stored is None or stored.expires_at < self._clock():
            return None
        return self._access_token(token, stored.client_id, stored.scopes, int(stored.expires_at))

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        """Sign a client out completely."""
        kind: TokenKind = "access" if isinstance(token, AccessToken) else "refresh"
        if stored := self._store.token(token.token, kind):
            self._store.revoke_grant(stored.grant_id)

    # Helpers

    def _issue(self, grant_id: str, client_id: str, scopes: list[str]) -> OAuthToken:
        now = self._clock()
        access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        self._store.save_token(
            access, StoredToken("access", grant_id, client_id, scopes, now + ACCESS_SECONDS)
        )
        self._store.save_token(
            refresh, StoredToken("refresh", grant_id, client_id, scopes, now + REFRESH_SECONDS)
        )
        return OAuthToken(
            access_token=access,
            refresh_token=refresh,
            expires_in=ACCESS_SECONDS,
            scope=" ".join(scopes),
        )

    def _access_token(
        self, token: str, client_id: str, scopes: list[str], expires_at: int | None
    ) -> AccessToken:
        return AccessToken(
            token=token,
            client_id=client_id,
            scopes=scopes,
            expires_at=expires_at,
            resource=self._resource,
            subject=_OWNER,
        )

    def _redirect_allowed(self, uri: str) -> bool:
        if uri in self._redirects:
            return True
        parts = urlsplit(uri)
        host = parts.netloc.rsplit(":", 1)[0] if parts.port else parts.netloc
        return parts.scheme == "http" and host in _LOOPBACK_HOSTS

    @staticmethod
    def _answer(request: LoginRequest, **result: str) -> str:
        return construct_redirect_uri(
            str(request.params.redirect_uri), **result, state=request.params.state
        )
