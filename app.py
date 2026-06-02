"""Claude Kontrol — entry point.

Everything lives in `core/`. This file just exposes the FastAPI instance
(so `uvicorn app:app` keeps working) and runs the server when executed
directly (`python app.py` / `start.bat`).

Modules:
    core.config        — env vars, paths
    core.db            — SQLite schema + helpers
    core.auth          — login, rate limit, require_auth dependency
    core.windows_input — Unicode SendInput typing, native scroll
    core.windows_apps  — multi-strategy app launcher
    core.screen        — fast capture (mss → PIL fallback) + MJPEG stream
    core.tools         — MCP @tool definitions + kontrol_mcp server
    core.conversations — /conversations, /messages, /macros, /stats
    core.files         — /upload, /d/{token}, /push/register
    core.gui_routes    — /mouse, /keyboard, /ws/control
    core.chat          — /chat SSE endpoint (Claude Agent SDK bridge)
    core.__init__      — FastAPI app factory, router wiring
"""
from core import app  # re-export for `uvicorn app:app`
from core.config import APP_VERSION, PORT


if __name__ == "__main__":
    import uvicorn

    print("=" * 60)
    print(f"  Claude Kontrol  v{APP_VERSION}")
    print(f"  http://localhost:{PORT}")
    print("=" * 60, flush=True)
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="warning")
