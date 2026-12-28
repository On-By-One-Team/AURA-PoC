import socket
import stat
import threading
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from aura.errors import AuthenticationError
from aura.oauth import OAuthConfig, TokenManager, _CallbackServer


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("localhost", 0))
        return s.getsockname()[1]


@pytest.fixture
def config(tmp_path: Path) -> OAuthConfig:
    return OAuthConfig(
        authorize_url="https://idp.test/authorize",
        token_url="https://idp.test/token",
        client_id="my-id",
        client_secret="TOP-SECRET",
        redirect_uri=f"http://localhost:{free_port()}/callback",
        token_file=tmp_path / "tokens.json",
    )


class FakeIdp:
    """Fake authorization server: records requests, answers with canned responses."""

    def __init__(self, responses: list[httpx.Response]) -> None:
        self.responses = responses
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.responses.pop(0)

    def form(self, index: int = -1) -> dict[str, str]:
        return {
            k: v[0] for k, v in parse_qs(self.requests[index].content.decode()).items()
        }


def manager(config: OAuthConfig, idp: FakeIdp, clock) -> TokenManager:
    return TokenManager(config, httpx.Client(transport=httpx.MockTransport(idp)), clock)


def token_response(
    access: str, refresh: str | None = "R1", expires_in: int = 300
) -> httpx.Response:
    body = {"access_token": access, "expires_in": expires_in}
    if refresh:
        body["refresh_token"] = refresh
    return httpx.Response(200, json=body)


def test_authorization_url_has_required_params_and_no_secret(config):
    url = manager(config, FakeIdp([]), lambda: 0).build_authorization_url("st4te")
    assert url.startswith("https://idp.test/authorize?")
    assert (
        "client_id=my-id" in url
        and "state=st4te" in url
        and "response_type=code" in url
    )
    assert "redirect_uri=http%3A%2F%2Flocalhost" in url
    assert "TOP-SECRET" not in url


def test_exchange_code_uses_basic_auth_and_saves_private_file(config):
    idp = FakeIdp([token_response("A1")])
    tm = manager(config, idp, lambda: 1000.0)
    tm.exchange_code("the-code")
    assert idp.requests[0].headers["Authorization"].startswith("Basic ")
    assert idp.form() == {
        "grant_type": "authorization_code",
        "code": "the-code",
        "redirect_uri": config.redirect_uri,
    }
    assert stat.S_IMODE(config.token_file.stat().st_mode) == 0o600
    assert tm.get_access_token() == "A1"


def test_valid_token_is_reused_without_http_call(config):
    idp = FakeIdp([token_response("A1")])
    now = [1000.0]
    tm = manager(config, idp, lambda: now[0])
    tm.exchange_code("c")
    now[0] += 100  # still valid (300 s lifetime)
    assert tm.get_access_token() == "A1"
    assert len(idp.requests) == 1


def test_expired_token_is_refreshed_and_refresh_token_kept(config):
    idp = FakeIdp([token_response("A1"), token_response("A2", refresh=None)])
    now = [1000.0]
    tm = manager(config, idp, lambda: now[0])
    tm.exchange_code("c")
    now[0] += 290  # inside the 30 s safety margin
    assert tm.get_access_token() == "A2"
    assert idp.form() == {"grant_type": "refresh_token", "refresh_token": "R1"}


def test_rotated_refresh_token_replaces_the_old_one(config):
    idp = FakeIdp(
        [token_response("A1"), token_response("A2", refresh="R2"), token_response("A3")]
    )
    now = [0.0]
    tm = manager(config, idp, lambda: now[0])
    tm.exchange_code("c")
    now[0] += 400
    tm.get_access_token()
    now[0] += 400
    tm.get_access_token()
    assert idp.form() == {"grant_type": "refresh_token", "refresh_token": "R2"}


def test_tokens_survive_restart(config):
    idp = FakeIdp([token_response("A1")])
    manager(config, idp, lambda: 0.0).exchange_code("c")
    assert manager(config, FakeIdp([]), lambda: 10.0).get_access_token() == "A1"


def test_refresh_rejected_asks_for_new_login_without_leaking_secrets(config):
    idp = FakeIdp(
        [token_response("A1"), httpx.Response(400, json={"error": "invalid_grant"})]
    )
    now = [0.0]
    tm = manager(config, idp, lambda: now[0])
    tm.exchange_code("c")
    now[0] += 400
    with pytest.raises(AuthenticationError) as e:
        tm.get_access_token()
    assert (
        "invalid_grant" in str(e.value)
        and "R1" not in str(e.value)
        and "TOP-SECRET" not in str(e.value)
    )


def test_not_logged_in(config):
    with pytest.raises(AuthenticationError, match="Not logged in"):
        manager(config, FakeIdp([]), lambda: 0.0).get_access_token()


def test_token_endpoint_unreachable(config):
    def boom(request):
        raise httpx.ConnectError("down")

    tm = TokenManager(
        config, httpx.Client(transport=httpx.MockTransport(boom)), lambda: 0.0
    )
    with pytest.raises(AuthenticationError, match="unreachable"):
        tm.exchange_code("c")


def test_repr_hides_secrets(config):
    assert "TOP-SECRET" not in repr(config)
    tokens = manager(
        config, FakeIdp([token_response("A1")]), lambda: 0.0
    ).exchange_code("c")
    assert "A1" not in repr(tokens) and "R1" not in repr(tokens)


def test_from_env_reports_missing_variables(monkeypatch):
    for var in (
        "AURA_OAUTH_AUTHORIZE_URL",
        "AURA_OAUTH_TOKEN_URL",
        "AURA_OAUTH_CLIENT_ID",
        "AURA_OAUTH_CLIENT_SECRET",
    ):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(AuthenticationError, match="AURA_OAUTH_CLIENT_ID"):
        OAuthConfig.from_env()


def run_callback(
    config: OAuthConfig, state: str, requests: list[str]
) -> tuple[str | None, str | None, list[int]]:
    server = _CallbackServer(config.redirect_uri, state)
    outcome: dict[str, str | None] = {}

    def wait() -> None:
        try:
            outcome["code"] = server.wait_for_code(timeout=10)
        except AuthenticationError as e:
            outcome["error"] = str(e)

    thread = threading.Thread(target=wait)
    thread.start()
    base = config.redirect_uri.rsplit("/", 1)[0]
    with httpx.Client(trust_env=False) as client:
        statuses = [client.get(base + path).status_code for path in requests]
    thread.join(15)
    return outcome.get("code"), outcome.get("error"), statuses


def test_callback_receives_code(config):
    code, error, statuses = run_callback(config, "S", ["/callback?code=abc&state=S"])
    assert (code, error, statuses) == ("abc", None, [200])


def test_callback_ignores_wrong_state_and_other_paths(config):
    code, _, statuses = run_callback(
        config,
        "S",
        ["/favicon.ico", "/callback?code=evil&state=X", "/callback?code=ok&state=S"],
    )
    assert code == "ok" and statuses == [404, 400, 200]


def test_callback_idp_error(config):
    code, error, _ = run_callback(
        config, "S", ["/callback?error=access_denied&state=S"]
    )
    assert code is None and "access_denied" in error


def test_port_in_use(config):
    first = _CallbackServer(config.redirect_uri, "S")
    try:
        with pytest.raises(AuthenticationError, match="Cannot listen"):
            _CallbackServer(config.redirect_uri, "S")
    finally:
        first._server.server_close()


def test_full_login_flow_with_simulated_browser(config, monkeypatch):
    """login(): listen, 'open the browser', receive the redirect, exchange the code, save tokens."""
    from urllib.parse import urlparse

    visited = []

    def fake_browser(url: str) -> bool:
        state = parse_qs(urlparse(url).query)["state"][0]

        def hit() -> None:
            with httpx.Client(trust_env=False) as c:
                c.get(f"{config.redirect_uri}?code=login-code&state={state}")

        threading.Thread(target=hit).start()
        visited.append(url)
        return True

    monkeypatch.setattr("aura.oauth.webbrowser.open", fake_browser)
    idp = FakeIdp([token_response("A1")])
    tm = manager(config, idp, lambda: 0.0)
    announced: list[str] = []
    tm.login(announce=announced.append)
    assert idp.form()["code"] == "login-code"
    assert tm.get_access_token() == "A1"
    assert visited and "TOP-SECRET" not in announced[0]
