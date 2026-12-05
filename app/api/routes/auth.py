import secrets

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import RedirectResponse

from app.core import store
from app.core.config import settings

router = APIRouter()

OAUTH_STATES: set[str] = set()   # short-lived, fine in memory
COOKIE = "dp_session"
MAX_AGE = 30 * 24 * 3600


def current_user(request: Request) -> dict:
    user = store.get_session(request.cookies.get(COOKIE, ""))
    if not user:
        raise HTTPException(status_code=401, detail="Sign in with GitHub first.")
    return user


@router.get("/auth/github/login")
def login():
    state = secrets.token_urlsafe(16)
    OAUTH_STATES.add(state)
    return RedirectResponse(
        "https://github.com/login/oauth/authorize"
        f"?client_id={settings.GITHUB_CLIENT_ID}&scope=public_repo&state={state}"
    )


@router.get("/auth/github/callback")
async def callback(code: str, state: str):
    if state not in OAUTH_STATES:
        raise HTTPException(status_code=400, detail="Invalid OAuth state.")
    OAUTH_STATES.discard(state)

    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(
            "https://github.com/login/oauth/access_token",
            headers={"Accept": "application/json"},
            data={
                "client_id": settings.GITHUB_CLIENT_ID,
                "client_secret": settings.GITHUB_CLIENT_SECRET.get_secret_value(),
                "code": code,
            },
        )
        token = r.json().get("access_token")
        if not token:
            raise HTTPException(status_code=400, detail="GitHub did not return a token.")
        profile = (await client.get(
            "https://api.github.com/user",
            headers={"Authorization": f"Bearer {token}"},
        )).json()

    sid = secrets.token_urlsafe(32)
    store.create_session(sid, token, profile["login"], profile.get("avatar_url", ""))
    resp = RedirectResponse(settings.FRONTEND_URL)
    # secure=True once you serve over HTTPS
    resp.set_cookie(COOKIE, sid, httponly=True, samesite="lax", secure=False, max_age=MAX_AGE)
    return resp


@router.get("/auth/me")
def me(request: Request):
    user = current_user(request)
    return {"login": user["login"], "avatar": user["avatar"]}


@router.post("/auth/logout")
def logout(request: Request, response: Response):
    store.delete_session(request.cookies.get(COOKIE, ""))
    response.delete_cookie(COOKIE)
    return {"ok": True}