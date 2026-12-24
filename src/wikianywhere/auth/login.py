"""The one page people see: approve or deny an app that wants to connect."""

import base64
import hashlib
import math
import time
from collections.abc import Callable
from html import escape
from urllib.parse import urlsplit

import anyio.to_thread
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response

from wikianywhere.auth.passwords import verify_password
from wikianywhere.auth.provider import LOOPBACK_HOSTS, LoginRequest, OwnerProvider

MAX_FAILURES = 5
FAILURE_WINDOW_SECONDS = 5 * 60

# Colors are Catppuccin Latte and Mocha.
_STYLE = """
:root { color-scheme: light dark; --base: #eff1f5; --card: #ffffff; --text: #4c4f69;
  --soft: #6c6f85; --line: #bcc0cc; --accent: #8839ef; --on-accent: #ffffff; --bad: #d20f39; }
@media (prefers-color-scheme: dark) { :root { --base: #1e1e2e; --card: #313244; --text: #cdd6f4;
  --soft: #a6adc8; --line: #585b70; --accent: #cba6f7; --on-accent: #1e1e2e; --bad: #f38ba8; } }
* { box-sizing: border-box; }
body { margin: 0; min-height: 100vh; display: grid; place-items: center; padding: 1rem;
  background: var(--base); color: var(--text); font: 1rem/1.5 system-ui, sans-serif; }
main { width: min(26rem, 100%); padding: 2rem; background: var(--card); border-radius: 1rem; }
h1 { margin: 0 0 1rem; font-size: 1.375rem; line-height: 1.3; }
p { margin: 0 0 1rem; } .soft { color: var(--soft); font-size: .9375rem; }
.bad { color: var(--bad); font-weight: 600; }
fieldset { margin: 0 0 1.25rem; padding: 0; border: 0; } legend, .label { font-weight: 600; }
fieldset label { display: flex; gap: .5rem; padding: .375rem 0; }
input[type=password] { width: 100%; margin: .25rem 0 1.25rem; padding: .625rem .75rem;
  font: inherit; color: inherit; background: var(--base); border: 1px solid var(--line);
  border-radius: .5rem; }
.actions { display: flex; gap: .75rem; }
button { flex: 1; padding: .625rem; font: inherit; font-weight: 600; border-radius: .5rem;
  border: 1px solid var(--line); background: none; color: inherit; cursor: pointer; }
button.primary { background: var(--accent); border-color: var(--accent); color: var(--on-accent); }
:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }
"""
_STYLE_HASH = base64.b64encode(hashlib.sha256(_STYLE.encode()).digest()).decode()


class Throttle:
    """Pause all password checks after too many failures.

    The limit is shared by everyone because a tunnel hides who is calling. Apps that
    are already signed in are not affected.
    """

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        """Start with no failures."""
        self._clock = clock
        self._failures: list[float] = []

    def seconds_to_wait(self) -> int:
        """Return 0 when another attempt is allowed."""
        now = self._clock()
        self._failures = [t for t in self._failures if now - t < FAILURE_WINDOW_SECONDS]
        if len(self._failures) < MAX_FAILURES:
            return 0
        return math.ceil(self._failures[-MAX_FAILURES] + FAILURE_WINDOW_SECONDS - now)

    def record_failure(self) -> None:
        """Count one wrong password."""
        self._failures.append(self._clock())


class LoginPage:
    """Handle `GET /login` and `POST /login`."""

    def __init__(self, provider: OwnerProvider, password_hash: str | None) -> None:
        """Approve requests held by `provider` when the password matches."""
        self._provider = provider
        self._password_hash = password_hash
        self._throttle = Throttle()
        # Each check needs 128 MiB, so never run two at once on a small machine.
        self._limiter = anyio.CapacityLimiter(1)

    async def __call__(self, request: Request) -> Response:
        """Show the page or act on the owner's decision."""
        request_id = request.query_params.get("request", "")
        login = self._provider.login_request(request_id)
        if login is None:
            return _page(
                "This link has expired",
                "<p>Go back to the app and choose Connect again.</p>",
                status=400,
            )
        if self._password_hash is None:
            return _page(
                "Password sign-in is off",
                "<p>Connect with the access token in a request header instead.</p>",
                status=403,
            )
        if request.method == "GET":
            return _form(login)
        return await self._decide(request, request_id, login, self._password_hash)

    async def _decide(
        self, request: Request, request_id: str, login: LoginRequest, password_hash: str
    ) -> Response:
        form = await request.form()
        if form.get("decision") != "allow":
            return _redirect(self._provider.deny(request_id))
        async with self._limiter:
            if wait := self._throttle.seconds_to_wait():
                message = f"Too many wrong passwords. Try again in {math.ceil(wait / 60)} minutes."
                return _form(login, message, status=429, headers={"Retry-After": str(wait)})
            correct = await anyio.to_thread.run_sync(
                verify_password, str(form.get("password", "")), password_hash
            )
            if not correct:
                self._throttle.record_failure()
        if not correct:
            return _form(login, "That password is not correct.", status=403)
        return _redirect(self._provider.approve(request_id, write=form.get("access") == "write"))


def _redirect(address: str | None) -> Response:
    if address is None:  # another tab answered first
        return _page("Already answered", "<p>You can close this page.</p>", status=400)
    return RedirectResponse(address, status_code=303, headers={"Cache-Control": "no-store"})


def _form(
    login: LoginRequest,
    error: str | None = None,
    *,
    status: int = 200,
    headers: dict[str, str] | None = None,
) -> HTMLResponse:
    redirect = urlsplit(str(login.params.redirect_uri))
    name, host = escape(login.client.client_name or "An app"), escape(redirect.netloc)
    local = (
        '<p class="bad">That address is a program on this computer. Continue only if you '
        "started this sign-in yourself, for example in Claude Code.</p>"
        if redirect.hostname in LOOPBACK_HOSTS
        else '<p class="soft">Continue only if you just chose Connect in that app.</p>'
    )
    alert = f'<p class="bad" role="alert">{escape(error)}</p>' if error else ""
    body = f"""
<p><strong>{name}</strong> wants to use your wiki. You will return to <strong>{host}</strong>.</p>
{local}
{alert}
<form method="post">
<fieldset><legend>Access</legend>
<label><input type="radio" name="access" value="write" checked> Read and change notes</label>
<label><input type="radio" name="access" value="read"> Read only</label></fieldset>
<label class="label" for="password">Password</label>
<input id="password" name="password" type="password" autocomplete="current-password" autofocus>
<div class="actions">
<button class="primary" name="decision" value="allow">Allow</button>
<button name="decision" value="deny">Deny</button></div>
</form>"""
    origin = f"{redirect.scheme}://{redirect.netloc}"
    return _page("Connect to your wiki", body, status=status, headers=headers, form_origin=origin)


def _page(
    title: str,
    body: str,
    *,
    status: int,
    headers: dict[str, str] | None = None,
    form_origin: str = "",
) -> HTMLResponse:
    policy = (
        f"default-src 'none'; style-src 'sha256-{_STYLE_HASH}'; "
        f"form-action 'self' {form_origin}; frame-ancestors 'none'; base-uri 'none'"
    )
    document = f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{title} · wikianywhere</title><style>{_STYLE}</style></head>
<body><main><h1>{title}</h1>{body}</main></body>
</html>"""
    return HTMLResponse(
        document,
        status_code=status,
        headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": policy,
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            **(headers or {}),
        },
    )
