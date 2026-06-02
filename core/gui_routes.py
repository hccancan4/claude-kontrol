"""HTTP + WebSocket routes for direct mouse/keyboard control from the phone.

  POST  /mouse           — JSON {action, dx,dy,button,amount}
  POST  /keyboard        — JSON {text} or {key} or {hotkey:[...]}
  WS    /ws/control      — binary or JSON; binary saves bandwidth for hot path
                            (mouse moves at 60Hz). See _OP_* in this file +
                            packBinary() in chat.html.
"""
from __future__ import annotations

import json
import struct as _struct

import pyautogui
from fastapi import APIRouter, Cookie, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from .auth import PASSWORD, require_auth
from .windows_input import native_scroll, type_unicode


router = APIRouter()


# ============ HTTP fallback (used when WS isn't available) ============

@router.post("/mouse")
async def mouse_action(request: Request, auth: str = Cookie(default=None)):
    require_auth(auth)
    data = await request.json()
    action = data.get("action")
    try:
        if action == "move":
            pyautogui.moveRel(int(data.get("dx", 0)), int(data.get("dy", 0)),
                              duration=0)
        elif action == "click":
            pyautogui.click(button=data.get("button", "left"))
        elif action == "double_click":
            pyautogui.doubleClick()
        elif action == "right_click":
            pyautogui.click(button="right")
        elif action == "down":
            pyautogui.mouseDown(button=data.get("button", "left"))
        elif action == "up":
            pyautogui.mouseUp(button=data.get("button", "left"))
        elif action == "scroll":
            if "dy" in data or "dx" in data:
                native_scroll(dy=int(data.get("dy", 0)), dx=int(data.get("dx", 0)))
            elif "amount" in data:
                native_scroll(dy=int(data.get("amount", 0)) * 120)
        else:
            return JSONResponse({"error": "unknown action"}, status_code=400)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)
    return {"ok": True}


@router.post("/keyboard")
async def keyboard_action(request: Request, auth: str = Cookie(default=None)):
    require_auth(auth)
    data = await request.json()
    try:
        if "text" in data:
            type_unicode(data["text"])
        elif "key" in data:
            pyautogui.press(data["key"])
        elif "hotkey" in data:
            keys = data["hotkey"]
            if isinstance(keys, list) and keys:
                pyautogui.hotkey(*keys)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)
    return {"ok": True}


# ============ WebSocket — binary opcodes for low-latency hot path ============
# Must mirror chat.html's packBinary() encoder.

_OP_MOVE             = 0x01  # int16 dx, int16 dy
_OP_CLICK            = 0x02
_OP_RIGHT_CLICK      = 0x03
_OP_DOUBLE_CLICK     = 0x04
_OP_DOWN             = 0x05  # u8 button (0=left, 1=right)
_OP_UP               = 0x06  # u8 button
_OP_SCROLL           = 0x07  # int16 dy, int16 dx
_OP_CLICK_AT         = 0x08  # int32 x, int32 y
_OP_RIGHT_CLICK_AT   = 0x09
_OP_DOUBLE_CLICK_AT  = 0x0A
_OP_MOVE_TO          = 0x0B


def _btn(b: int) -> str:
    return "right" if b == 1 else "left"


def _handle_binary(data: bytes):
    if not data:
        return
    op = data[0]
    try:
        if op == _OP_MOVE:
            dx, dy = _struct.unpack_from("<hh", data, 1)
            pyautogui.moveRel(dx, dy, _pause=False)
        elif op == _OP_CLICK:
            pyautogui.click(_pause=False)
        elif op == _OP_RIGHT_CLICK:
            pyautogui.click(button="right", _pause=False)
        elif op == _OP_DOUBLE_CLICK:
            pyautogui.doubleClick(_pause=False)
        elif op == _OP_DOWN:
            pyautogui.mouseDown(
                button=_btn(data[1]) if len(data) > 1 else "left", _pause=False
            )
        elif op == _OP_UP:
            pyautogui.mouseUp(
                button=_btn(data[1]) if len(data) > 1 else "left", _pause=False
            )
        elif op == _OP_SCROLL:
            dy, dx = _struct.unpack_from("<hh", data, 1)
            native_scroll(dy=dy, dx=dx)
        elif op == _OP_CLICK_AT:
            x, y = _struct.unpack_from("<ii", data, 1)
            pyautogui.click(x=x, y=y, _pause=False)
        elif op == _OP_RIGHT_CLICK_AT:
            x, y = _struct.unpack_from("<ii", data, 1)
            pyautogui.click(x=x, y=y, button="right", _pause=False)
        elif op == _OP_DOUBLE_CLICK_AT:
            x, y = _struct.unpack_from("<ii", data, 1)
            pyautogui.doubleClick(x=x, y=y, _pause=False)
        elif op == _OP_MOVE_TO:
            x, y = _struct.unpack_from("<ii", data, 1)
            pyautogui.moveTo(x, y, _pause=False)
    except Exception:
        pass


def _handle_json(data: dict):
    t = data.get("type")
    try:
        if t == "move":
            pyautogui.moveRel(int(data.get("dx", 0)), int(data.get("dy", 0)),
                              _pause=False)
        elif t == "click":
            pyautogui.click(button=data.get("button", "left"), _pause=False)
        elif t == "right_click":
            pyautogui.click(button="right", _pause=False)
        elif t == "double_click":
            pyautogui.doubleClick(_pause=False)
        elif t == "down":
            pyautogui.mouseDown(button=data.get("button", "left"), _pause=False)
        elif t == "up":
            pyautogui.mouseUp(button=data.get("button", "left"), _pause=False)
        elif t == "scroll":
            if "dy" in data or "dx" in data:
                native_scroll(dy=int(data.get("dy", 0)), dx=int(data.get("dx", 0)))
            elif "amount" in data:
                native_scroll(dy=int(data.get("amount", 0)) * 120)
        elif t == "click_at":
            pyautogui.click(
                x=int(data.get("x", 0)), y=int(data.get("y", 0)),
                button=data.get("button", "left"), _pause=False,
            )
        elif t == "right_click_at":
            pyautogui.click(
                x=int(data.get("x", 0)), y=int(data.get("y", 0)),
                button="right", _pause=False,
            )
        elif t == "double_click_at":
            pyautogui.doubleClick(
                x=int(data.get("x", 0)), y=int(data.get("y", 0)), _pause=False,
            )
        elif t == "move_to":
            pyautogui.moveTo(
                int(data.get("x", 0)), int(data.get("y", 0)), _pause=False,
            )
        elif t == "key":
            pyautogui.press(data["key"], _pause=False)
        elif t == "hotkey":
            keys = data.get("hotkey", [])
            if isinstance(keys, list) and keys:
                pyautogui.hotkey(*keys, _pause=False)
        elif t == "text":
            type_unicode(data.get("text", ""))
    except Exception:
        pass


@router.websocket("/ws/control")
async def ws_control(websocket: WebSocket):
    cookies = websocket.cookies
    if cookies.get("auth") != PASSWORD:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    try:
        while True:
            msg = await websocket.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            payload_bytes = msg.get("bytes")
            payload_text = msg.get("text")
            if payload_bytes:
                _handle_binary(payload_bytes)
            elif payload_text:
                try:
                    _handle_json(json.loads(payload_text))
                except Exception:
                    pass
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
