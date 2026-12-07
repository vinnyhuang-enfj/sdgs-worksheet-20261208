"""Use the platform's verified account session, with a PKCE browser handoff."""
import base64
import hashlib
import json
import secrets
import re
import time
import os
import urllib.error
import urllib.parse
import urllib.request
import jwt
from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse
from starlette.concurrency import run_in_threadpool

ORIGIN = os.getenv("PLATFORM_ORIGIN", "https://sdgs-action-platform.vercel.app").rstrip("/")
CALLBACK = os.getenv("WORKSHEET_ORIGIN", "https://sdgs-worksheet-20261208.vercel.app").rstrip("/") + "/auth/sso/callback"


def platform_request(path, token=None, payload=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(ORIGIN + path, headers=headers,
        data=json.dumps(payload).encode() if payload is not None else None)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        if error.code in (400, 401, 403, 404):
            raise HTTPException(401, "系統登入已失效，請重新登入") from error
        raise HTTPException(503, "系統登入暫時無法驗證") from error
    except (urllib.error.URLError, TimeoutError, ValueError):
        raise HTTPException(503, "系統登入暫時無法驗證")


def install_sso(app, secret, secure):
    @app.get("/sso/login")
    def start_login(admin: bool = False, academic_year_id: int | None = None):
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        params={"client_id": "worksheet-20261208", "redirect_uri": CALLBACK, "state": state, "code_challenge": challenge, "login_type": "staff" if admin else "student"}
        if academic_year_id is not None:
            params["academic_year_id"]=academic_year_id
        response = RedirectResponse(ORIGIN + "/sso/authorize?" + urllib.parse.urlencode(params), status_code=302)
        pending = jwt.encode({"state": state, "verifier": verifier, "admin": admin, "exp": int(time.time()) + 300}, secret, algorithm="HS256")
        response.set_cookie("worksheet_pending", pending, max_age=300, httponly=True, secure=secure, samesite="lax")
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/auth/sso/callback")
    async def finish_login(request: Request, code: str, state: str):
        try:
            pending = jwt.decode(request.cookies.get("worksheet_pending", ""), secret, algorithms=["HS256"])
            if not secrets.compare_digest(state, pending["state"]):
                raise ValueError()
        except (jwt.InvalidTokenError, ValueError, KeyError):
            raise HTTPException(400, "登入要求已失效，請從課程登錄重新開始")
        result = await run_in_threadpool(platform_request, "/api/auth/sso/exchange", None, {
            "client_id": "worksheet-20261208", "redirect_uri": CALLBACK, "code": code, "code_verifier": pending["verifier"]})
        if pending["admin"] and result["user"]["account_type"] != "staff":
            raise HTTPException(403, "此帳號沒有課程管理權限")
        if not pending["admin"] and result["user"]["account_type"] != "student":
            raise HTTPException(403, "課程登錄請使用學員帳號登入")
        response = RedirectResponse("/", status_code=302)
        session = jwt.encode({"access_token": result["access_token"], "exp": int(time.time()) + 86400 * 7}, secret, algorithm="HS256")
        response.set_cookie("worksheet_session", session, max_age=86400*7, httponly=True, secure=secure, samesite="lax")
        response.delete_cookie("worksheet_pending")
        response.headers.update({"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
        return response

    @app.get("/sso/logout")
    def logout():
        response = RedirectResponse(ORIGIN + "/?sso_logout=1", status_code=302)
        for key in ("worksheet_session", "worksheet_pending", "token", "admin_token"):
            response.delete_cookie(key)
        return response
