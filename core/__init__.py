"""FastAPI app factory + router wiring.

Importing `core.app` gives you the fully configured FastAPI instance —
all routers registered, gzip middleware on, /static mounted, and the
small static-file shortcuts (/sw.js, /manifest.json, /favicon.ico,
/.well-known/assetlinks.json) declared.
"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import APP_VERSION, STATIC_DIR
from . import auth as _auth
from . import chat as _chat
from . import conversations as _conv
from . import files as _files
from . import gui_routes as _gui
from . import screen as _screen


def create_app() -> FastAPI:
    app = FastAPI(title="Claude Kontrol", version=APP_VERSION)

    # Gzip JSON/HTML responses larger than 500 bytes (skips small +
    # already-compressed media like JPEG screenshots).
    app.add_middleware(GZipMiddleware, minimum_size=500)

    # /static serves PWA assets, icons, etc.
    # /uploads is intentionally NOT mounted publicly — Claude reads files
    # via local disk path.
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    # ---- PWA / manifest shortcuts ----
    @app.get("/sw.js")
    async def service_worker():
        return FileResponse(
            STATIC_DIR / "sw.js",
            media_type="application/javascript",
            headers={"Service-Worker-Allowed": "/"},
        )

    @app.get("/manifest.json")
    async def manifest():
        return FileResponse(
            STATIC_DIR / "manifest.json",
            media_type="application/manifest+json",
        )

    @app.get("/.well-known/assetlinks.json")
    async def asset_links():
        path = STATIC_DIR / "assetlinks.json"
        if path.exists():
            return FileResponse(path, media_type="application/json")
        return JSONResponse([])

    @app.get("/favicon.ico")
    async def favicon():
        return FileResponse(STATIC_DIR / "favicon.png", media_type="image/png")

    # ---- Feature routers (order is mostly cosmetic) ----
    app.include_router(_auth.router)          # /, /login, /logout
    app.include_router(_conv.router)          # /conversations, /messages, /macros, /stats
    app.include_router(_files.router)         # /upload, /d/{token}, /push/register
    app.include_router(_screen.router)        # /screen-stream, /screen-once, /screen-info
    app.include_router(_gui.router)           # /mouse, /keyboard, ws /ws/control
    app.include_router(_chat.router)          # /chat (SSE)

    return app


# Module-level instance for `uvicorn core:app` and slim app.py entry.
app = create_app()
