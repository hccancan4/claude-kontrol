"""Native Windows input via SendInput + mouse_event.

- type_unicode(text): writes Unicode (incl. Turkish chars) — bypasses keyboard layout.
- native_scroll(dy=, dx=): smooth vertical/horizontal wheel via mouse_event.
- pyautogui is configured to skip its 100ms internal pause for low-latency input.
"""
from __future__ import annotations

import ctypes

import pyautogui


# pyautogui safety / latency tuning
pyautogui.FAILSAFE = False
pyautogui.PAUSE = 0


# ---- Native Windows scroll (sub-notch, both axes) ----
_user32 = None
try:
    _user32 = ctypes.windll.user32
    _user32.mouse_event.argtypes = [
        ctypes.c_uint, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_void_p,
    ]
    _user32.mouse_event.restype = None
except Exception:
    _user32 = None

_MOUSEEVENTF_WHEEL = 0x0800
_MOUSEEVENTF_HWHEEL = 0x01000


def native_scroll(dy: int = 0, dx: int = 0):
    if _user32 is None:
        if dy:
            pyautogui.scroll(int(dy / 120) or (1 if dy > 0 else -1), _pause=False)
        return
    if dy:
        _user32.mouse_event(_MOUSEEVENTF_WHEEL, 0, 0, int(dy), 0)
    if dx:
        _user32.mouse_event(_MOUSEEVENTF_HWHEEL, 0, 0, int(dx), 0)


# ---- Unicode-aware text input via SendInput (KEYEVENTF_UNICODE) ----
# pyautogui.write only does ASCII via scan codes — useless for ş/ğ/ı/ç/ö/ü.
# SendInput with KEYEVENTF_UNICODE injects the literal char regardless of layout.

_PUL = ctypes.POINTER(ctypes.c_ulong)


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_long), ("dy", ctypes.c_long),
        ("mouseData", ctypes.c_ulong), ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong), ("dwExtraInfo", _PUL),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort),
        ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong),
        ("dwExtraInfo", _PUL),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", ctypes.c_ulong),
        ("wParamL", ctypes.c_short), ("wParamH", ctypes.c_ushort),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong), ("u", _INPUT_UNION)]


_INPUT_KEYBOARD = 1
_KEYEVENTF_UNICODE = 0x0004
_KEYEVENTF_KEYUP = 0x0002
_VK_RETURN = 0x0D
_VK_TAB = 0x09


def type_unicode(text: str):
    """Type `text` into the focused window. Supports any Unicode (Turkish, emoji, etc.).

    Falls back to pyautogui.write if SendInput is unavailable (non-Windows).
    """
    if _user32 is None or not text:
        pyautogui.write(text, interval=0.005)
        return
    inputs = []
    for ch in text:
        if ch in ("\n", "\r"):
            for flags in (0, _KEYEVENTF_KEYUP):
                ki = _KEYBDINPUT(_VK_RETURN, 0, flags, 0, None)
                inputs.append(_INPUT(_INPUT_KEYBOARD, _INPUT_UNION(ki=ki)))
        elif ch == "\t":
            for flags in (0, _KEYEVENTF_KEYUP):
                ki = _KEYBDINPUT(_VK_TAB, 0, flags, 0, None)
                inputs.append(_INPUT(_INPUT_KEYBOARD, _INPUT_UNION(ki=ki)))
        else:
            code = ord(ch)
            for flags in (_KEYEVENTF_UNICODE, _KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP):
                ki = _KEYBDINPUT(0, code, flags, 0, None)
                inputs.append(_INPUT(_INPUT_KEYBOARD, _INPUT_UNION(ki=ki)))
    if not inputs:
        return
    arr = (_INPUT * len(inputs))(*inputs)
    _user32.SendInput(len(inputs), arr, ctypes.sizeof(_INPUT))
