"""OAuth2 authorization-code flow for the KNX IoT API (MyVimar login).

Endpoints and credentials come from environment variables (see config.env.example). Tokens are never logged or printed.
Run `uv run aura-login` once: it saves the tokens, then the server refreshes them by itself.
"""

import html
import json
import logging
import os
import secrets
import threading
import time
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from aura.errors import AuthenticationError

logger = logging.getLogger(__name__)

DEFAULT_REDIRECT_URI = "http://localhost:5000/"
DEFAULT_TOKEN_FILE = ".aura_tokens.json"
DEFAULT_EXPIRES_IN_SECONDS = 300  # Vimar: access token lasts 5 minutes
EXPIRY_MARGIN_SECONDS = (
    30.0  # refresh slightly early, never send a token about to expire
)
LOGIN_TIMEOUT_SECONDS = 180.0
HTTP_TIMEOUT_SECONDS = 10.0


@dataclass(frozen=True)
class OAuthConfig:
    authorize_url: str
    token_url: str
    client_id: str
    client_secret: str = field(repr=False)
    redirect_uri: str = DEFAULT_REDIRECT_URI
    scope: str | None = None
    token_file: Path = Path(DEFAULT_TOKEN_FILE)

    @classmethod
    def from_env(cls) -> "OAuthConfig":
        required = {
            "authorize_url": "AURA_OAUTH_AUTHORIZE_URL",
            "token_url": "AURA_OAUTH_TOKEN_URL",
            "client_id": "AURA_OAUTH_CLIENT_ID",
            "client_secret": "AURA_OAUTH_CLIENT_SECRET",
        }
        missing = [var for var in required.values() if not os.environ.get(var)]
        if missing:
            raise AuthenticationError(
                f"Missing environment variables: {', '.join(missing)}"
            )
        return cls(
            **{key: os.environ[var] for key, var in required.items()},
            redirect_uri=os.environ.get(
                "AURA_OAUTH_REDIRECT_URI", DEFAULT_REDIRECT_URI
            ),
            scope=os.environ.get("AURA_OAUTH_SCOPE") or None,
            token_file=Path(
                os.environ.get("AURA_OAUTH_TOKEN_FILE", DEFAULT_TOKEN_FILE)
            ),
        )


@dataclass(frozen=True)
class TokenSet:
    access_token: str = field(repr=False)
    refresh_token: str | None = field(repr=False)
    expires_at: float

    def is_expired(self, now: float) -> bool:
        return now >= self.expires_at - EXPIRY_MARGIN_SECONDS


def _load_tokens(path: Path) -> TokenSet | None:
    try:
        data = json.loads(path.read_text())
        return TokenSet(
            data["access_token"], data.get("refresh_token"), float(data["expires_at"])
        )
    except (OSError, ValueError, KeyError):
        return None


def _save_tokens(path: Path, tokens: TokenSet) -> None:
    """Write atomically with owner-only permissions (0600)."""
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(
            {
                "access_token": tokens.access_token,
                "refresh_token": tokens.refresh_token,
                "expires_at": tokens.expires_at,
            },
            f,
        )
    os.replace(tmp, path)


class _CallbackServer:
    """Tiny local HTTP server that receives the redirect after the MyVimar login."""

    def __init__(self, redirect_uri: str, expected_state: str) -> None:
        parsed = urlparse(redirect_uri)
        self._path = parsed.path or "/"
        self._expected_state = expected_state
        self.code: str | None = None
        self.error: str | None = None
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                url = urlparse(self.path)
                if url.path != owner._path:
                    return self._reply(404, "Not found")
                params = parse_qs(url.query)
                # Requests with a wrong state are ignored: they must not abort a real login.
                if not secrets.compare_digest(
                    params.get("state", [""])[0].encode(),
                    owner._expected_state.encode(),
                ):
                    return self._reply(400, "Invalid state")
                if "error" in params:
                    owner.error = params["error"][0]
                    return self._reply(400, "Login failed. Check the terminal.")
                code = params.get("code", [""])[0]
                if not code:
                    owner.error = "missing_code"
                    return self._reply(400, "Login failed: no authorization code.")
                owner.code = code
                self._reply(
                    200,
                    "Login completed. You can close this window and return to the terminal.",
                )

            def _reply(self, status: int, message: str) -> None:
                body = f"<!doctype html><meta charset=utf-8><title>AURA</title><h2>AURA</h2><p>{html.escape(message)}</p>"
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(
                self, format: str, *args: object
            ) -> None:  # never log URLs: they hold the code
                return

        try:
            self._server = HTTPServer(
                (parsed.hostname or "localhost", parsed.port or 80), Handler
            )
        except OSError as e:
            raise AuthenticationError(
                f"Cannot listen on {parsed.hostname}:{parsed.port} ({e.strerror})"
            ) from e
        self._server.timeout = 1.0

    def wait_for_code(self, timeout: float) -> str:
        deadline = time.monotonic() + timeout
        try:
            while (
                self.code is None and self.error is None and time.monotonic() < deadline
            ):
                self._server.handle_request()
        finally:
            self._server.server_close()
        if self.error:
            raise AuthenticationError(
                f"The authorization server returned an error: {self.error}"
            )
        if self.code is None:
            raise AuthenticationError("Login timed out")
        return self.code


class TokenManager:
    """Gets, stores and refreshes the access token. Thread-safe."""

    def __init__(
        self,
        config: OAuthConfig,
        client: httpx.Client | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._config = config
        self._client = client or httpx.Client(timeout=HTTP_TIMEOUT_SECONDS)
        self._clock = clock
        self._lock = threading.Lock()
        self._tokens: TokenSet | None = None

    def build_authorization_url(self, state: str) -> str:
        """URL to open in the browser. It never contains the client secret."""
        params = {
            "response_type": "code",
            "client_id": self._config.client_id,
            "redirect_uri": self._config.redirect_uri,
            "state": state,
        }
        if self._config.scope:
            params["scope"] = self._config.scope
        separator = "&" if "?" in self._config.authorize_url else "?"
        return f"{self._config.authorize_url}{separator}{urlencode(params)}"

    def exchange_code(self, code: str) -> TokenSet:
        """Swap the authorization code for access and refresh tokens."""
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self._config.redirect_uri,
        }
        tokens = self._request_tokens(form, previous_refresh_token=None)
        self._store(tokens)
        return tokens

    def login(
        self, announce: Callable[[str], None] = print, open_browser: bool = True
    ) -> None:
        """Interactive login: listen on the redirect URI, open the browser, exchange the code."""
        state = secrets.token_urlsafe(16)
        server = _CallbackServer(
            self._config.redirect_uri, state
        )  # bind BEFORE opening the browser
        url = self.build_authorization_url(state)
        announce(f"Open this URL to log in with MyVimar:\n{url}")
        if open_browser:
            webbrowser.open(url)
        self.exchange_code(server.wait_for_code(LOGIN_TIMEOUT_SECONDS))

    def get_access_token(self) -> str:
        """Return a valid access token, refreshing it first if it is expired or about to be."""
        with self._lock:
            if self._tokens is None:
                self._tokens = _load_tokens(self._config.token_file)
            if self._tokens is None:
                raise AuthenticationError(
                    "Not logged in: run `uv run aura-login` first"
                )
            if self._tokens.is_expired(self._clock()):
                if not self._tokens.refresh_token:
                    raise AuthenticationError(
                        "Access token expired and no refresh token: log in again"
                    )
                logger.info("Access token expired, refreshing")
                form = {
                    "grant_type": "refresh_token",
                    "refresh_token": self._tokens.refresh_token,
                }
                self._store(
                    self._request_tokens(
                        form, previous_refresh_token=self._tokens.refresh_token
                    )
                )
            return self._tokens.access_token

    def _store(self, tokens: TokenSet) -> None:
        self._tokens = tokens
        _save_tokens(self._config.token_file, tokens)

    def _request_tokens(
        self, form: dict[str, str], previous_refresh_token: str | None
    ) -> TokenSet:
        try:
            response = self._client.post(
                self._config.token_url,
                data=form,
                auth=(self._config.client_id, self._config.client_secret),  # HTTP Basic
                headers={"Accept": "application/json"},
            )
        except httpx.HTTPError as e:
            raise AuthenticationError(
                f"Token endpoint unreachable: {type(e).__name__}"
            ) from e
        if response.status_code != 200:
            detail = ""
            try:
                detail = f" ({response.json().get('error', '')})"
            except ValueError:
                pass
            raise AuthenticationError(
                f"Token endpoint answered {response.status_code}{detail}: log in again"
            )
        try:
            body = response.json()
            access_token = body["access_token"]
        except (ValueError, KeyError) as e:
            raise AuthenticationError("Unexpected token response format") from e
        expires_in = float(body.get("expires_in", DEFAULT_EXPIRES_IN_SECONDS))
        # Some servers rotate the refresh token, others keep the old one valid.
        refresh_token = body.get("refresh_token") or previous_refresh_token
        return TokenSet(access_token, refresh_token, self._clock() + expires_in)


def main() -> None:
    """Entry point of `aura-login`: interactive MyVimar login."""
    try:
        TokenManager(OAuthConfig.from_env()).login()
    except AuthenticationError as e:
        raise SystemExit(f"Login failed: {e}") from e
    print(
        "Login completed. Tokens saved."
    )  # output per l'utente da terminale, non un log


if __name__ == "__main__":
    main()
