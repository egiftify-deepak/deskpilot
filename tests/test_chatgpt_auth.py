"""Sign in with ChatGPT: URLs, PKCE, the callback flow, token refresh (no network)."""

import base64
import hashlib
import threading
import time
import urllib.parse
import urllib.request

import pytest

from deskpilot.chatgpt_auth import (
    PLAN_SCOPE,
    REGISTRATION_CLIENT_ID,
    ChatGPTAuth,
    ChatGPTSession,
    SessionStore,
    SignInError,
    authorize_url,
    pkce_pair,
)
from deskpilot.platforms import IS_WINDOWS


def plain_store(tmp_path):
    return SessionStore(tmp_path / "s.bin", protect=lambda b: b[::-1], unprotect=lambda b: b[::-1])


class FakeResponse:
    def __init__(self, status, data):
        self.status_code, self._data = status, data

    def json(self):
        return self._data


class FakeHttp:
    def __init__(self, responses):
        self.responses = list(responses)
        self.posts = []

    def post(self, url, data=None, headers=None):
        self.posts.append((url, data))
        return self.responses.pop(0)

    def get(self, url):
        return FakeResponse(200, {"revocation_endpoint": "https://auth.example/revoke"})


def tokens(scope=f"openid email offline_access resource.invoke {PLAN_SCOPE}"):
    payload = base64.urlsafe_b64encode(b'{"email":"me@example.com"}').rstrip(b"=").decode()
    return {"access_token": "AT", "refresh_token": "RT", "expires_in": 3600, "scope": scope,
            "id_token": f"x.{payload}.y"}


def test_pkce_and_authorize_url():
    verifier, challenge = pkce_pair()
    assert 43 <= len(verifier) <= 128
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert challenge == expected
    url = authorize_url(client_id=REGISTRATION_CLIENT_ID, redirect_uri="http://127.0.0.1:1455/auth/callback",
                        state="s", nonce="n", challenge=challenge, host_id="urn:uuid:1", first_registration=True)
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert q["client_id"] == [REGISTRATION_CLIENT_ID] and q["agent_name_hint"] == ["DeskPilot"]
    assert q["code_challenge_method"] == ["S256"] and q["resource"] == ["https://api.openai.com/v1"]
    assert PLAN_SCOPE in q["scope"][0] and q["ext_agent_host_id"] == ["urn:uuid:1"]
    later = authorize_url(client_id="oaiapp_1", redirect_uri="r", state="s", nonce="n", challenge="c",
                          host_id="h", first_registration=False)
    assert "agent_name_hint" not in later


def browser_that_approves(client_id="oaiapp_123", error=None):
    def open_browser(url):
        q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(url).query).items()}
        params = {"error": error} if error else {"code": "CODE", "state": q["state"], "client_id": client_id}
        callback = f"{q['redirect_uri']}?{urllib.parse.urlencode(params)}"
        threading.Thread(target=lambda: urllib.request.urlopen(callback, timeout=5).read(), daemon=True).start()
    return open_browser


def test_first_sign_in_registers_and_saves(tmp_path):
    http = FakeHttp([FakeResponse(200, tokens())])
    auth = ChatGPTAuth("urn:uuid:1", store=plain_store(tmp_path), http=http, open_browser=browser_that_approves())
    session = auth.sign_in(timeout=10)
    assert session.client_id == "oaiapp_123" and session.plan_enabled and session.email == "me@example.com"
    url, form = http.posts[0]
    assert form["grant_type"] == "authorization_code" and form["client_id"] == "oaiapp_123"
    assert form["code"] == "CODE" and form["code_verifier"] and form["resource"] == "https://api.openai.com/v1"
    assert auth.session.refresh_token == "RT"


def test_sign_in_without_plan_scope_is_an_error(tmp_path):
    http = FakeHttp([FakeResponse(200, tokens(scope="openid email"))])
    auth = ChatGPTAuth("h", store=plain_store(tmp_path), http=http, open_browser=browser_that_approves())
    with pytest.raises(SignInError, match="plan"):
        auth.sign_in(timeout=10)


def test_cancelled_sign_in(tmp_path):
    auth = ChatGPTAuth("h", store=plain_store(tmp_path), http=FakeHttp([]),
                       open_browser=browser_that_approves(error="access_denied"))
    with pytest.raises(SignInError, match="cancelled"):
        auth.sign_in(timeout=10)


def test_refresh_and_terminal_refresh_error(tmp_path):
    store = plain_store(tmp_path)
    store.save(ChatGPTSession(client_id="oaiapp_1", access_token="old", refresh_token="RT0",
                              expires_at=time.time() - 10, plan_enabled=True))
    http = FakeHttp([FakeResponse(200, tokens())])
    auth = ChatGPTAuth("h", store=store, http=http)
    assert auth.access_token() == "AT"
    assert http.posts[0][1] == {"grant_type": "refresh_token", "client_id": "oaiapp_1", "refresh_token": "RT0",
                                "resource": "https://api.openai.com/v1"}
    assert auth.access_token() == "AT" and len(http.posts) == 1  # still valid: no second refresh

    store.save(ChatGPTSession(client_id="oaiapp_1", access_token="x", refresh_token="RT1",
                              expires_at=time.time() - 10, plan_enabled=True))
    auth = ChatGPTAuth("h", store=store, http=FakeHttp([FakeResponse(400, {"error": "refresh_token_expired"})]))
    with pytest.raises(SignInError, match="Sign in again"):
        auth.access_token()
    assert store.load().client_id == "oaiapp_1" and not store.load().signed_in


def test_sign_out_keeps_client_id(tmp_path):
    store = plain_store(tmp_path)
    store.save(ChatGPTSession(client_id="oaiapp_1", access_token="a", refresh_token="r",
                              expires_at=time.time() + 100, plan_enabled=True))
    http = FakeHttp([FakeResponse(200, {})])
    ChatGPTAuth("h", store=store, http=http).sign_out()
    assert http.posts[0][1]["token"] == "r" and http.posts[0][1]["token_type_hint"] == "refresh_token"
    assert store.load().client_id == "oaiapp_1" and not store.load().signed_in


@pytest.mark.skipif(not IS_WINDOWS, reason="uses the platform's real encryption (DPAPI)")
def test_platform_store_round_trip(tmp_path):
    store = SessionStore(tmp_path / "real.bin")
    store.save(ChatGPTSession(client_id="c", access_token="secret-token", plan_enabled=True))
    assert b"secret-token" not in (tmp_path / "real.bin").read_bytes()
    assert store.load().access_token == "secret-token"
