"""Login + rate limiting + auth dependency.

Exposes:
  - require_auth(cookie) — raises 401 if cookie != PASSWORD
  - router — APIRouter with /, /login, /logout
"""
from __future__ import annotations

import time
from collections import defaultdict
from pathlib import Path

from fastapi import APIRouter, Cookie, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .config import (
    BASE_DIR,
    LOGIN_BLOCK_MINUTES,
    MAX_LOGIN_ATTEMPTS,
    PASSWORD,
)


# ---- Rate limiting (in-memory, per-IP) ----
_login_attempts: dict[str, list[float]] = defaultdict(list)


def is_blocked(ip: str) -> bool:
    now = time.time()
    cutoff = now - (LOGIN_BLOCK_MINUTES * 60)
    _login_attempts[ip] = [t for t in _login_attempts[ip] if t > cutoff]
    return len(_login_attempts[ip]) >= MAX_LOGIN_ATTEMPTS


def record_attempt(ip: str):
    _login_attempts[ip].append(time.time())


def clear_attempts(ip: str):
    _login_attempts[ip] = []


# ---- Auth dependency (raises 401 if cookie missing/wrong) ----

def require_auth(auth):
    if auth != PASSWORD:
        raise HTTPException(status_code=401, detail="unauthorized")


# ---- Helpers ----

def load_html(name: str) -> str:
    """Read a top-level HTML template (chat.html / login.html)."""
    return (BASE_DIR / name).read_text(encoding="utf-8")


# ---- Routes ----
router = APIRouter()


@router.get("/", response_class=HTMLResponse)
async def index(auth: str = Cookie(default=None)):
    if auth != PASSWORD:
        return RedirectResponse("/login")
    return HTMLResponse(load_html("chat.html"))


@router.get("/login", response_class=HTMLResponse)
async def login_page(error: str = ""):
    html = load_html("login.html")
    err_html = ""
    if error == "1":
        err_html = '<p class="text-red-400 text-sm text-center">Şifre yanlış.</p>'
    elif error == "blocked":
        err_html = (
            '<p class="text-red-400 text-sm text-center">'
            f"Çok fazla yanlış deneme. {LOGIN_BLOCK_MINUTES} dakika sonra dene.</p>"
        )
    return HTMLResponse(html.replace("{{error}}", err_html))


@router.post("/login")
async def login_submit(request: Request, password: str = Form(...)):
    ip = request.client.host if request.client else "unknown"
    if is_blocked(ip):
        return RedirectResponse("/login?error=blocked", status_code=303)

    if password == PASSWORD:
        clear_attempts(ip)
        resp = RedirectResponse("/", status_code=303)
        resp.set_cookie("auth", PASSWORD, max_age=60 * 60 * 24 * 30, httponly=True)
        return resp

    record_attempt(ip)
    return RedirectResponse("/login?error=1", status_code=303)


@router.post("/logout")
async def logout():
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie("auth")
    return resp
