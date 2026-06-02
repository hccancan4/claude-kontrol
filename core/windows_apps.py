"""Open-app strategy helpers.

Six independent launch strategies for `open_app(name=...)`, tried in priority order:
    1. focus existing window  (skip browser windows so Chrome's "WhatsApp" tab
                                isn't mistaken for the desktop app)
    2. known classic exe path  (avoids Notepad/Notepad++ confusion)
    3. known URI scheme        (only if registry has a real handler — no
                                fall-through to the "find an app" dialog)
    4. PowerShell Get-StartApps + AUMID  (covers Microsoft Store apps)
    5. generic registered URI  (e.g. `obsidian:`)
    6. plain os.startfile(name)
    7. Win+search → Enter
    8. web URL fallback (only for known apps that have one)

Each helper returns either a success message string or None.
"""
from __future__ import annotations

import asyncio
import os
import subprocess

import pyautogui

from .windows_input import type_unicode


# ---- Static known-app maps ----

# Direct exe paths for classic Windows apps — bypasses Get-StartApps confusion
# (e.g., Notepad++ in Start Menu would otherwise win over classic Notepad).
_KNOWN_EXES: dict[str, str] = {
    "notepad":     "C:\\Windows\\System32\\notepad.exe",
    "calc":        "C:\\Windows\\System32\\calc.exe",
    "calculator":  "C:\\Windows\\System32\\calc.exe",
    "mspaint":     "C:\\Windows\\System32\\mspaint.exe",
    "paint":       "C:\\Windows\\System32\\mspaint.exe",
    "explorer":    "C:\\Windows\\explorer.exe",
    "cmd":         "C:\\Windows\\System32\\cmd.exe",
    "powershell":  "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe",
    "regedit":     "C:\\Windows\\regedit.exe",
    "taskmgr":     "C:\\Windows\\System32\\Taskmgr.exe",
    "snippingtool": "C:\\Windows\\System32\\SnippingTool.exe",
    "control":     "C:\\Windows\\System32\\control.exe",
}


# For each app: try URI first; fall back to web URL only if URI handler isn't registered
_KNOWN_APPS: dict[str, dict] = {
    "whatsapp": {"uri": "whatsapp://",       "web": "https://web.whatsapp.com"},
    "spotify":  {"uri": "spotify:",          "web": "https://open.spotify.com"},
    "discord":  {"uri": "discord:",          "web": "https://discord.com/app"},
    "telegram": {"uri": "tg://",             "web": "https://web.telegram.org"},
    "slack":    {"uri": "slack:",            "web": "https://slack.com"},
    "zoom":     {"uri": "zoommtg:",          "web": "https://zoom.us"},
    "skype":    {"uri": "skype:",            "web": "https://web.skype.com"},
    "teams":    {"uri": "msteams:",          "web": "https://teams.microsoft.com"},
    "outlook":  {"uri": "outlook:",          "web": "https://outlook.live.com"},
    "gmail":    {"uri": None,                "web": "https://mail.google.com"},
    "youtube":  {"uri": None,                "web": "https://youtube.com"},
    "settings": {"uri": "ms-settings:",      "web": None},
    "store":    {"uri": "ms-windows-store:", "web": None},
    "edge":     {"uri": "microsoft-edge:",   "web": None},
}


# ---- Window class filters (don't focus a browser tab when user wants the desktop app) ----
_BROWSER_CLASSES = {
    "Chrome_WidgetWin_1",       # Chrome, Edge, Brave, Opera
    "MozillaWindowClass",       # Firefox
    "ApplicationFrameWindow",   # UWP wrapper (Edge UWP, etc.)
}
_BROWSER_TITLE_HINTS = (
    " - Google Chrome", " - Microsoft​Edge", " - Microsoft Edge",
    " — Mozilla Firefox", " - Mozilla Firefox", " - Brave", " - Opera",
)


# ---- Strategy primitives ----

def has_uri_handler(scheme: str) -> bool:
    """True if Windows registry has a real handler registered for this URI scheme.

    Without this check, os.startfile("foo:") on an unregistered scheme silently
    pops a Windows "find an app" dialog instead of raising.
    """
    try:
        import winreg
        bare = scheme.split(":", 1)[0]
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, bare) as key:
            try:
                winreg.QueryValueEx(key, "URL Protocol")
            except FileNotFoundError:
                return False
            try:
                with winreg.OpenKey(key, r"shell\open\command") as cmd_key:
                    value, _ = winreg.QueryValueEx(cmd_key, None)
                    return bool(value and "shell32.dll" not in value.lower())
            except (FileNotFoundError, OSError):
                return False
    except Exception:
        return False


def find_app_aumid(name: str):
    """Use PowerShell Get-StartApps to find an installed app's AppUserModelID by name."""
    try:
        safe = name.replace("'", "''")
        ps_cmd = (
            f"$apps = Get-StartApps | Where-Object {{ $_.Name -like '*{safe}*' }} | "
            f"Select-Object -First 1; if ($apps) {{ $apps.AppID }}"
        )
        r = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
            capture_output=True, text=True, timeout=5,
        )
        out = (r.stdout or "").strip()
        return out or None
    except Exception:
        return None


def try_focus_existing(name: str) -> bool:
    """If a visible NON-BROWSER window's title contains `name`, focus it.

    Browser tabs named after web apps (e.g. Chrome with WhatsApp Web) are skipped
    so we don't accidentally focus a web tab when the user wants the desktop app.
    """
    try:
        from pywinauto import Desktop
        needle = name.lower()
        for w in Desktop(backend="uia").windows():
            try:
                if not w.is_visible():
                    continue
                title = w.window_text() or ""
                if needle not in title.lower():
                    continue
                try:
                    cls = w.class_name() or ""
                    if cls in _BROWSER_CLASSES:
                        continue
                except Exception:
                    pass
                if any(hint.lower() in title.lower() for hint in _BROWSER_TITLE_HINTS):
                    continue
                w.set_focus()
                return True
            except Exception:
                continue
    except Exception:
        pass
    return False


# ---- Per-strategy launch attempts ----

def launch_known_exe(lname: str):
    exe = _KNOWN_EXES.get(lname)
    if not exe or not os.path.exists(exe):
        return None
    try:
        os.startfile(exe)
        return f"'{lname}' başlatıldı ({exe})"
    except Exception:
        return None


def launch_known_uri(lname: str):
    info = _KNOWN_APPS.get(lname)
    if not info:
        return None
    uri = info.get("uri")
    if not uri or not has_uri_handler(uri):
        return None
    try:
        os.startfile(uri)
        return f"{lname} ({uri}) açıldı"
    except Exception:
        return None


def launch_aumid(name: str):
    aumid = find_app_aumid(name)
    if not aumid:
        return None
    try:
        subprocess.Popen(["explorer.exe", f"shell:appsFolder\\{aumid}"])
        return f"'{name}' başlatıldı (AUMID: {aumid})"
    except Exception:
        return None


def launch_generic_uri(lname: str):
    uri = f"{lname}:"
    if not has_uri_handler(uri):
        return None
    try:
        os.startfile(uri)
        return f"'{uri}' URI ile açıldı"
    except Exception:
        return None


def launch_plain_exe(name: str):
    try:
        os.startfile(name)
        return f"'{name}' başlatıldı"
    except Exception:
        return None


async def launch_winsearch(name: str):
    try:
        pyautogui.press("win", _pause=False)
        await asyncio.sleep(0.4)
        type_unicode(name)
        await asyncio.sleep(0.7)
        pyautogui.press("enter", _pause=False)
        return f"Win+search ile '{name}' denendi"
    except Exception:
        return None


def launch_web_fallback(lname: str):
    info = _KNOWN_APPS.get(lname)
    web = info.get("web") if info else None
    if not web:
        return None
    try:
        os.startfile(web)
        return f"desktop bulunamadı, '{web}' web sürümü açıldı"
    except Exception:
        return None
