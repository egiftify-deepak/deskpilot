"""Sign in with ChatGPT (OpenAI's open-source "plan usage" flow).

The user signs in in their browser; requests then run against their ChatGPT plan
instead of an API key. Flow (developers.openai.com/siwc/token-sharing-open-source):

- Public client with PKCE (S256) and a loopback redirect http://127.0.0.1:<port>/auth/callback.
- First sign-in registers with client_id=dynamic_agent_client plus agent_name_hint and a
  stable ext_agent_host_id; the callback returns the issued client_id, which is reused.
- Tokens: access token (1 hour) and a rotating refresh token (30 days).

Tokens are kept in a file encrypted with Windows DPAPI (readable only by this Windows
user); they are never logged.
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import http.server
import json
import logging
import secrets
import socket
import threading
import time
import urllib.parse
import webbrowser
from ctypes import wintypes
from dataclasses import asdict, dataclass
from pathlib import Path

from .config import config_dir

log = logging.getLogger(__name__)

AUTHORIZE_URL = "https://auth.openai.com/api/accounts/authorize"
TOKEN_URL = "https://auth.openai.com/api/accounts/oauth/token"
DISCOVERY_URL = "https://auth.openai.com/.well-known/openid-configuration"
RESOURCE = "https://api.openai.com/v1"
SCOPES = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"
PLAN_SCOPE = "chatgpt.tokens.use.direct"
REGISTRATION_CLIENT_ID = "dynamic_agent_client"
APP_NAME = "DeskPilot"
PREFERRED_PORT = 1455
CALLBACK_PATH = "/auth/callback"
SIGN_IN_TIMEOUT = 300

_TERMINAL_REFRESH_ERRORS = {
    "invalid_grant", "invalid_refresh_token", "token_expired", "refresh_token_expired",
    "refresh_token_invalidated", "refresh_token_reused",
}


class SignInError(Exception):
    """A user-facing message about signing in."""


@dataclass
class ChatGPTSession:
    client_id: str = ""
    access_token: str = ""
    refresh_token: str = ""
    expires_at: float = 0.0
    email: str = ""
    plan_enabled: bool = False

    @property
    def signed_in(self) -> bool:
        return bool(self.refresh_token or (self.access_token and self.expires_at > time.time()))


# ---- storage (DPAPI) --------------------------------------------------------------
class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    buffer = ctypes.create_string_buffer(data, len(data))
    blob_in = _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    blob_out = _Blob()
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    if protect:
        ok = fn(ctypes.byref(blob_in), "DeskPilot ChatGPT session", None, None, None, 0, ctypes.byref(blob_out))
    else:
        ok = fn(ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out))
    if not ok:
        raise OSError(ctypes.get_last_error(), "Windows could not protect the ChatGPT session")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


class SessionStore:
    def __init__(self, path: Path | None = None, protect=None, unprotect=None):
        self.path = path or (config_dir() / "chatgpt_session.bin")
        self._protect = protect or (lambda b: _dpapi(b, True))
        self._unprotect = unprotect or (lambda b: _dpapi(b, False))

    def load(self) -> ChatGPTSession:
        try:
            raw = self._unprotect(self.path.read_bytes())
            data = json.loads(raw.decode("utf-8"))
            return ChatGPTSession(**{k: v for k, v in data.items() if k in ChatGPTSession.__dataclass_fields__})
        except FileNotFoundError:
            return ChatGPTSession()
        except Exception as exc:
            log.warning("Ignoring an unreadable ChatGPT session: %s", type(exc).__name__)
            return ChatGPTSession()

    def save(self, session: ChatGPTSession) -> None:
        self.path.write_bytes(self._protect(json.dumps(asdict(session)).encode("utf-8")))


# ---- PKCE / URL helpers --------------------------------------------------------------
def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    return verifier, challenge


def authorize_url(*, client_id: str, redirect_uri: str, state: str, nonce: str, challenge: str,
                  host_id: str, first_registration: bool) -> str:
    params = {
        "client_id": client_id,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "scope": SCOPES,
        "resource": RESOURCE,
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "ext_agent_host_id": host_id,
    }
    if first_registration:
        params["agent_name_hint"] = APP_NAME
    return f"{AUTHORIZE_URL}?{urllib.parse.urlencode(params, quote_via=urllib.parse.quote)}"


def _free_port(preferred: int) -> int:
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
                return sock.getsockname()[1]
            except OSError:
                continue
    raise SignInError("Couldn't open a local port for the sign-in callback.")


def _email_from_id_token(id_token: str) -> str:
    try:
        payload = id_token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return str(json.loads(base64.urlsafe_b64decode(payload)).get("email", ""))
    except Exception:
        return ""


# ---- the sign-in manager ------------------------------------------------------------------
class ChatGPTAuth:
    def __init__(self, host_id: str, store: SessionStore | None = None, http=None, open_browser=webbrowser.open):
        self.host_id = host_id
        self.store = store or SessionStore()
        self._http = http
        self._open_browser = open_browser
        self._lock = threading.Lock()

    def _client(self):
        if self._http is None:
            import httpx

            self._http = httpx.Client(timeout=30)
        return self._http

    @property
    def session(self) -> ChatGPTSession:
        return self.store.load()

    def sign_in(self, timeout: float = SIGN_IN_TIMEOUT) -> ChatGPTSession:
        """Opens the browser and blocks until the user finishes (or the timeout passes)."""
        saved = self.store.load()
        first = not saved.client_id
        client_id = saved.client_id or REGISTRATION_CLIENT_ID
        verifier, challenge = pkce_pair()
        state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
        port = _free_port(PREFERRED_PORT)
        redirect_uri = f"http://127.0.0.1:{port}{CALLBACK_PATH}"

        result: dict = {}
        done = threading.Event()

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 - http.server API
                parsed = urllib.parse.urlparse(self.path)
                if parsed.path != CALLBACK_PATH:
                    self.send_response(404)
                    self.end_headers()
                    return
                result.update({k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()})
                ok = "code" in result and result.get("state") == state
                body = ("<h1>DeskPilot is connected to ChatGPT</h1><p>You can close this tab.</p>" if ok else
                        "<h1>Sign-in didn't finish</h1><p>Go back to DeskPilot and try again.</p>")
                page = f"<!doctype html><html lang='en'><title>DeskPilot</title><body style='font-family:sans-serif'>{body}</body></html>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(page.encode("utf-8"))
                done.set()

            def log_message(self, *args):
                pass

        # The listener starts before the browser opens, as the flow requires.
        server = http.server.HTTPServer(("127.0.0.1", port), Handler)
        thread = threading.Thread(target=server.serve_forever, name="deskpilot-chatgpt-callback", daemon=True)
        thread.start()
        try:
            url = authorize_url(client_id=client_id, redirect_uri=redirect_uri, state=state, nonce=nonce,
                                challenge=challenge, host_id=self.host_id, first_registration=first)
            self._open_browser(url)
            if not done.wait(timeout):
                raise SignInError("Sign-in timed out. Try again and approve DeskPilot in the browser tab.")
        finally:
            server.shutdown()
            server.server_close()

        if result.get("error"):
            if result["error"] == "access_denied":
                raise SignInError("Sign-in was cancelled in the browser.")
            raise SignInError(f"ChatGPT sign-in failed: {result.get('error_description') or result['error']}")
        if result.get("state") != state or "code" not in result:
            raise SignInError("The sign-in response didn't match. Try again.")
        callback_client = result.get("client_id")
        if first:
            if not callback_client:
                raise SignInError("OpenAI didn't return a client ID for DeskPilot. Try again.")
            client_id = callback_client
        elif callback_client and callback_client != client_id:
            raise SignInError("OpenAI returned a different client ID than expected. Try again.")

        tokens = self._token_request({
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": result["code"],
            "code_verifier": verifier,
            "redirect_uri": redirect_uri,
            "resource": RESOURCE,
        })
        session = self._session_from_tokens(client_id, tokens, previous=saved)
        self.store.save(session)
        if not session.plan_enabled:
            raise SignInError("You're signed in, but your ChatGPT plan didn't allow DeskPilot to use it. "
                              "Use a Plus or Pro plan, or switch to an OpenAI API key.")
        return session

    def access_token(self) -> str:
        """A valid access token, refreshing it when it is about to expire."""
        with self._lock:  # refresh tokens rotate: never refresh twice at once
            session = self.store.load()
            if not session.signed_in:
                raise SignInError("Sign in with ChatGPT in Settings first.")
            if not session.plan_enabled:
                raise SignInError("Your ChatGPT sign-in doesn't include plan usage. Sign in again in Settings.")
            if session.access_token and session.expires_at - 120 > time.time():
                return session.access_token
            if not session.refresh_token:
                raise SignInError("Your ChatGPT sign-in has expired. Sign in again in Settings.")
            try:
                tokens = self._token_request({
                    "grant_type": "refresh_token",
                    "client_id": session.client_id,
                    "refresh_token": session.refresh_token,
                    "resource": RESOURCE,
                })
            except _TokenError as exc:
                if exc.code in _TERMINAL_REFRESH_ERRORS:
                    self.store.save(ChatGPTSession(client_id=session.client_id))
                    raise SignInError("Your ChatGPT sign-in has ended. Sign in again in Settings.") from None
                raise SignInError(f"Couldn't renew the ChatGPT sign-in: {exc.code}") from None
            session = self._session_from_tokens(session.client_id, tokens, previous=session)
            self.store.save(session)
            return session.access_token

    def sign_out(self) -> None:
        session = self.store.load()
        if session.refresh_token:
            try:
                endpoint = self._client().get(DISCOVERY_URL).json().get("revocation_endpoint")
                if endpoint:
                    self._client().post(endpoint, data={"token": session.refresh_token,
                                                        "token_type_hint": "refresh_token",
                                                        "client_id": session.client_id})
            except Exception as exc:
                log.warning("Couldn't revoke the ChatGPT sign-in: %s", type(exc).__name__)
        # Keep the issued client ID: later sign-ins must reuse it.
        self.store.save(ChatGPTSession(client_id=session.client_id))

    def _token_request(self, form: dict) -> dict:
        response = self._client().post(TOKEN_URL, data=form, headers={"Accept": "application/json"})
        try:
            data = response.json()
        except ValueError:
            data = {}
        if response.status_code != 200:
            code = data.get("error") if isinstance(data.get("error"), str) else str(response.status_code)
            raise _TokenError(code)
        return data

    @staticmethod
    def _session_from_tokens(client_id: str, tokens: dict, previous: ChatGPTSession) -> ChatGPTSession:
        scopes = set(str(tokens.get("scope", "")).split())
        return ChatGPTSession(
            client_id=client_id,
            access_token=tokens.get("access_token", ""),
            refresh_token=tokens.get("refresh_token") or previous.refresh_token,
            expires_at=time.time() + float(tokens.get("expires_in") or 3600),
            email=_email_from_id_token(tokens.get("id_token", "")) or previous.email,
            plan_enabled=PLAN_SCOPE in scopes,
        )


class _TokenError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code
