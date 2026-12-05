"""Tests for app/api/routes/auth.py using a minimal FastAPI app.

GitHub is never contacted: the OAuth callback's httpx client is replaced by a
fake. The real app (app.main) is not imported, so no embedding model loads.
"""
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.api.routes import auth
from app.core import store


@pytest.fixture(autouse=True)
def clean_states():
    auth.OAUTH_STATES.clear()
    yield
    auth.OAUTH_STATES.clear()


@pytest.fixture
def client(db):
    app = FastAPI()
    app.include_router(auth.router)

    @app.get("/protected")
    def protected(user: dict = Depends(auth.current_user)):
        return {"login": user["login"]}

    return TestClient(app, follow_redirects=False)


def signed_in(client, login="octocat", token="gho_tok", sid="sid-123"):
    store.create_session(sid, token, login, "http://a/av.png")
    client.cookies.set(auth.COOKIE, sid)
    return sid


# -------------------------------------------------------------- 401 guard

def test_me_requires_sign_in(client):
    r = client.get("/auth/me")
    assert r.status_code == 401
    assert "Sign in" in r.json()["detail"]


def test_protected_route_rejects_unknown_cookie(client):
    client.cookies.set(auth.COOKIE, "forged")
    assert client.get("/protected").status_code == 401


def test_me_returns_profile_when_signed_in(client):
    signed_in(client)
    r = client.get("/auth/me")
    assert r.status_code == 200
    assert r.json() == {"login": "octocat", "avatar": "http://a/av.png"}


def test_me_never_exposes_the_github_token(client):
    signed_in(client, token="gho_supersecret")
    assert "gho_supersecret" not in client.get("/auth/me").text


def test_current_user_dependency_returns_token_for_backend_use(client):
    signed_in(client, token="gho_tok")
    assert client.get("/protected").json() == {"login": "octocat"}


# ------------------------------------------------------------------ login

def test_login_redirects_to_github_with_state(client):
    r = client.get("/auth/github/login")
    assert r.status_code in (302, 307)
    url = urlparse(r.headers["location"])
    assert (url.scheme, url.netloc, url.path) == (
        "https", "github.com", "/login/oauth/authorize")
    query = parse_qs(url.query)
    assert query["client_id"] == ["test-client-id"]
    assert query["scope"] == ["public_repo"]
    assert query["state"][0] in auth.OAUTH_STATES


def test_each_login_gets_a_fresh_state(client):
    for _ in range(3):
        client.get("/auth/github/login")
    assert len(auth.OAUTH_STATES) == 3


# --------------------------------------------------------------- callback

def test_callback_rejects_unknown_state(client):
    r = client.get("/auth/github/callback", params={"code": "c", "state": "forged"})
    assert r.status_code == 400
    assert r.json()["detail"] == "Invalid OAuth state."


def test_callback_requires_code_and_state(client):
    assert client.get("/auth/github/callback").status_code == 422
    assert client.get("/auth/github/callback", params={"code": "c"}).status_code == 422


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


def fake_github(monkeypatch, token_payload, profile=None):
    calls = []

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, url, **kw):
            calls.append(("post", url, kw))
            return FakeResponse(token_payload)

        async def get(self, url, **kw):
            calls.append(("get", url, kw))
            return FakeResponse(profile or {})

    monkeypatch.setattr(auth, "httpx", SimpleNamespace(AsyncClient=FakeClient))
    return calls


def test_callback_without_token_from_github_is_400(client, monkeypatch):
    fake_github(monkeypatch, {"error": "bad_verification_code"})
    auth.OAUTH_STATES.add("s1")
    r = client.get("/auth/github/callback", params={"code": "c", "state": "s1"})
    assert r.status_code == 400
    assert "token" in r.json()["detail"]


def test_callback_success_creates_encrypted_session_and_cookie(client, monkeypatch, db):
    calls = fake_github(
        monkeypatch,
        {"access_token": "gho_realtoken"},
        {"login": "octocat", "avatar_url": "http://a/av.png"},
    )
    auth.OAUTH_STATES.add("s1")

    r = client.get("/auth/github/callback", params={"code": "abc", "state": "s1"})

    assert r.status_code in (302, 307)
    assert r.headers["location"] == "http://localhost:5173"

    set_cookie = r.headers["set-cookie"].lower()
    assert f"{auth.COOKIE}=" in set_cookie
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie

    # the cookie works and the stored token round-trips
    me = client.get("/auth/me")
    assert me.json()["login"] == "octocat"
    sid = client.cookies.get(auth.COOKIE)
    assert store.get_session(sid)["token"] == "gho_realtoken"

    # the code was exchanged with the configured client credentials
    post = next(c for c in calls if c[0] == "post")
    assert post[2]["data"]["code"] == "abc"
    assert post[2]["data"]["client_id"] == "test-client-id"
    # the profile request used the new token
    get = next(c for c in calls if c[0] == "get")
    assert get[2]["headers"]["Authorization"] == "Bearer gho_realtoken"


def test_oauth_state_is_single_use(client, monkeypatch):
    fake_github(monkeypatch, {"access_token": "t"}, {"login": "octocat"})
    auth.OAUTH_STATES.add("s1")
    first = client.get("/auth/github/callback", params={"code": "c", "state": "s1"})
    assert first.status_code in (302, 307)
    replay = client.get("/auth/github/callback", params={"code": "c", "state": "s1"})
    assert replay.status_code == 400


def test_failed_exchange_still_consumes_the_state(client, monkeypatch):
    fake_github(monkeypatch, {})
    auth.OAUTH_STATES.add("s1")
    client.get("/auth/github/callback", params={"code": "c", "state": "s1"})
    assert "s1" not in auth.OAUTH_STATES


# ----------------------------------------------------------------- logout

def test_logout_deletes_server_side_session(client):
    sid = signed_in(client)
    r = client.post("/auth/logout")
    assert r.status_code == 200
    assert r.json() == {"ok": True}
    assert store.get_session(sid) is None


def test_logout_clears_cookie(client):
    signed_in(client)
    r = client.post("/auth/logout")
    assert f"{auth.COOKIE}=" in r.headers["set-cookie"]
    assert client.get("/auth/me").status_code == 401


def test_logout_without_session_is_harmless(client):
    r = client.post("/auth/logout")
    assert r.status_code == 200


def test_logout_requires_post(client):
    assert client.get("/auth/logout").status_code == 405
