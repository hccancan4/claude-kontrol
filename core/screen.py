"""Screen capture, cursor overlay, image-to-screen scale, and HTTP endpoints.

- fast_grab(): mss-first capture with PIL.ImageGrab fallback (thread-safe via TLS)
- _draw_cursor(img, x, y): overlays a cursor arrow onto a screenshot
- screenshot_scale: tracks last screenshot's image→screen ratio so click coords
  Claude returns in image space can be auto-translated to real screen pixels
- routes: /screen-stream (MJPEG), /screen-once, /screen-info
"""
from __future__ import annotations

import asyncio
import io
import threading

from fastapi import APIRouter, Cookie
from fastapi.responses import StreamingResponse
from PIL import Image, ImageGrab, ImageDraw

import pyautogui

from .auth import require_auth


# ============ Capture: mss with PIL fallback ============
# mss is much faster than PIL.ImageGrab on Windows (3-10x).
# IMPORTANT: mss instances are thread-affined — must be created and used in the
# same thread. We use thread-local storage so each worker thread keeps its own
# warm instance, avoiding "different thread" errors from FastAPI's executor pool.

try:
    import mss as _mss_module
    _mss_factory = getattr(_mss_module, "MSS", None) or _mss_module.mss
except Exception:
    _mss_factory = None

_mss_tls = threading.local()


def _get_mss():
    if _mss_factory is None:
        return None
    sct = getattr(_mss_tls, "sct", None)
    if sct is None:
        try:
            sct = _mss_factory()
            _mss_tls.sct = sct
        except Exception:
            sct = None
    return sct


def fast_grab():
    """Fast screen grab using mss when available, else fall back to PIL.ImageGrab."""
    sct = _get_mss()
    if sct is not None:
        try:
            mon = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
            raw = sct.grab(mon)
            return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        except Exception:
            try:
                _mss_tls.sct = None  # reset on failure so next call retries
            except Exception:
                pass
    try:
        return ImageGrab.grab()
    except Exception:
        return Image.new("RGB", (640, 360), (40, 40, 40))


# ============ Cursor overlay ============
_CURSOR_ARROW = [
    (0, 0), (0, 17), (5, 13), (9, 21),
    (11, 20), (7, 12), (13, 12),
]


def draw_cursor(img, x: int, y: int):
    """Draw a white-with-black-outline cursor arrow at (x, y) on `img`."""
    try:
        draw = ImageDraw.Draw(img)
        pts = [(x + dx, y + dy) for dx, dy in _CURSOR_ARROW]
        draw.polygon(pts, fill="white")
        n = len(pts)
        for i in range(n):
            draw.line([pts[i], pts[(i + 1) % n]], fill="black", width=2)
    except Exception:
        pass


# ============ Screenshot scale tracking ============
# Updated by take_screenshot tool; read by click/drag tools to translate
# image-space coords (what Claude sees) to real screen pixels.
screenshot_scale: dict = {
    "sx": 1.0, "sy": 1.0,
    "sw": 1920, "sh": 1080,
    "iw": 1920, "ih": 1080,
}


def scale_to_screen(x: int, y: int) -> tuple[int, int]:
    sx = screenshot_scale.get("sx", 1.0) or 1.0
    sy = screenshot_scale.get("sy", 1.0) or 1.0
    return int(round(x * sx)), int(round(y * sy))


# ============ HTTP routes ============
router = APIRouter()


@router.get("/screen-stream")
async def screen_stream(auth: str = Cookie(default=None), q: int = 60, fps: int = 6):
    require_auth(auth)
    fps = max(1, min(fps, 60))
    quality = max(30, min(q, 90))
    delay = 1.0 / fps
    boundary = b"frame"
    loop = asyncio.get_event_loop()

    def _grab():
        img = fast_grab()
        sw, sh = img.size
        try:
            cx, cy = pyautogui.position()
        except Exception:
            cx, cy = -100, -100
        img.thumbnail((1280, 720))
        nw, nh = img.size
        if sw > 0 and sh > 0:
            tx = int(cx * nw / sw)
            ty = int(cy * nh / sh)
            draw_cursor(img, tx, ty)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality, optimize=False)
        return buf.getvalue()

    async def generate():
        try:
            while True:
                frame = await loop.run_in_executor(None, _grab)
                yield (
                    b"--" + boundary + b"\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    b"Content-Length: " + str(len(frame)).encode() + b"\r\n\r\n"
                    + frame + b"\r\n"
                )
                await asyncio.sleep(delay)
        except (asyncio.CancelledError, GeneratorExit, ConnectionError):
            return
        except Exception:
            return

    return StreamingResponse(
        generate(),
        media_type="multipart/x-mixed-replace; boundary=" + boundary.decode(),
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/screen-once")
async def screen_once(auth: str = Cookie(default=None)):
    require_auth(auth)
    img = fast_grab()
    sw, sh = img.size
    try:
        cx, cy = pyautogui.position()
    except Exception:
        cx, cy = -100, -100
    img.thumbnail((1920, 1080))
    nw, nh = img.size
    if sw > 0 and sh > 0:
        draw_cursor(img, int(cx * nw / sw), int(cy * nh / sh))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=80)
    buf.seek(0)
    return StreamingResponse(buf, media_type="image/jpeg")


@router.get("/screen-info")
async def screen_info(auth: str = Cookie(default=None)):
    require_auth(auth)
    w, h = pyautogui.size()
    return {"width": w, "height": h}
