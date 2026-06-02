"""MCP tools exposed to Claude — every @tool function lives here.

Group:
  - take_screenshot, take_region_screenshot       (vision)
  - share_file                                    (PC → phone)
  - click, type_text, press_key, hotkey, scroll,
    drag, wait                                    (GUI primitives)
  - open_app                                      (multi-strategy launcher)
  - find_text                                     (Windows native OCR)
  - list_windows, focus_window, get_active_window (window mgmt)

All tools return either {"content":[{"type":"text","text":...}]} or with image
content alongside. _tool_ok / _tool_err keep the response shape consistent.

The module also assembles `kontrol_mcp` (the SDK MCP server) with all tools
registered — chat.py imports it.
"""
from __future__ import annotations

import asyncio
import base64
import io
from pathlib import Path

import pyautogui
from claude_agent_sdk import create_sdk_mcp_server, tool

from .screen import (
    draw_cursor,
    fast_grab,
    scale_to_screen,
    screenshot_scale,
)
from .windows_input import native_scroll, type_unicode
from . import windows_apps as wa


# ---- Result-shape helpers (consistent OK/Hata text in Turkish) ----

def _tool_ok(text: str) -> dict:
    return {"content": [{"type": "text", "text": f"OK: {text}"}]}


def _tool_err(text: str) -> dict:
    return {
        "content": [{"type": "text", "text": f"Hata: {text}"}],
        "is_error": True,
    }


# ============ VISION ============

@tool(
    "take_screenshot",
    "Kullanıcının bilgisayar ekranının görüntüsünü alır. Cursor pozisyonu beyaz okla işaretlidir. Ekran çözünürlüğü ve fare konumu metin olarak da döner. Click koordinatlarını GÖRÜNTÜ piksellerinde ver — sunucu otomatik gerçek ekrana ölçekler.",
    {},
)
async def take_screenshot(args):
    img = fast_grab()
    sw, sh = img.size
    try:
        cx, cy = pyautogui.position()
    except Exception:
        cx, cy = -1, -1
    # 1280x720 keeps JSON payload comfortably under the SDK's 1MB JSON limit.
    img.thumbnail((1280, 720))
    iw, ih = img.size
    if sw > 0 and sh > 0 and 0 <= cx <= sw and 0 <= cy <= sh:
        draw_cursor(img, int(cx * iw / sw), int(cy * ih / sh))
    # Save scale so click()/drag() coords from Claude get auto-translated.
    screenshot_scale.update({
        "sx": sw / iw if iw else 1.0,
        "sy": sh / ih if ih else 1.0,
        "sw": sw, "sh": sh, "iw": iw, "ih": ih,
    })
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=72, optimize=True)
    encoded = base64.b64encode(buf.getvalue()).decode()
    return {
        "content": [
            {"type": "image", "data": encoded, "mimeType": "image/jpeg"},
            {
                "type": "text",
                "text": (
                    f"Gerçek ekran: {sw}x{sh} px. Görüntü: {iw}x{ih} px. "
                    f"Cursor (gerçek): ({cx},{cy}). "
                    f"Ölçek (görüntü→ekran): x*{sw/iw:.3f}, y*{sh/ih:.3f}. "
                    "click/drag koordinatlarını GÖRÜNTÜ piksellerinde ver, otomatik ölçeklenir."
                ),
            },
        ]
    }


@tool(
    "take_region_screenshot",
    "Ekranın belirli bir bölgesinin küçük screenshot'ını alır (full screen yerine). Detayı incelemek/doğrulamak için. x,y: bölge sol-üst köşe (GÖRÜNTÜ piksellerinde), w,h: genişlik+yükseklik. Tüm değerler son screenshot'ın görüntü uzayında.",
    {"x": int, "y": int, "w": int, "h": int},
)
async def take_region_screenshot_tool(args):
    x = int(args.get("x", 0))
    y = int(args.get("y", 0))
    w = int(args.get("w", 0))
    h = int(args.get("h", 0))
    if w <= 0 or h <= 0:
        return _tool_err("w ve h > 0 olmalı")
    try:
        sx = screenshot_scale.get("sx", 1.0) or 1.0
        sy = screenshot_scale.get("sy", 1.0) or 1.0
        rx, ry = int(x * sx), int(y * sy)
        rw, rh = int(w * sx), int(h * sy)

        full = fast_grab()
        sw, sh = full.size
        rx = max(0, min(rx, sw - 1))
        ry = max(0, min(ry, sh - 1))
        rw = max(1, min(rw, sw - rx))
        rh = max(1, min(rh, sh - ry))
        region = full.crop((rx, ry, rx + rw, ry + rh))

        buf = io.BytesIO()
        region.save(buf, format="JPEG", quality=88, optimize=True)
        encoded = base64.b64encode(buf.getvalue()).decode()
        return {
            "content": [
                {"type": "image", "data": encoded, "mimeType": "image/jpeg"},
                {"type": "text", "text": f"Bölge: ekran ({rx},{ry}) {rw}x{rh}. Görüntü ({x},{y}) {w}x{h}."},
            ]
        }
    except Exception as e:
        return _tool_err(str(e))


# ============ FILE SHARE (PC → phone) ============
# The chat handler intercepts share_file calls to register a download token and
# emit an SSE 'share' event for the UI download card. The tool itself just
# validates the path and confirms.

@tool(
    "share_file",
    "Bilgisayardaki bir dosyayı kullanıcının telefonuna indirilebilir hale getirir. Dosya 24 saat boyunca aktif kalır. Path parametresi dosyanın TAM yolunu (absolute path) almalı.",
    {"path": str},
)
async def share_file(args):
    p = Path(args.get("path", ""))
    try:
        p = p.resolve()
    except Exception:
        return _tool_err(f"geçersiz yol: {p}")
    if not p.exists() or not p.is_file():
        return _tool_err(f"dosya bulunamadı: {p}")
    size = p.stat().st_size
    return _tool_ok(
        f"dosya paylaşıma alındı: {p.name} ({size} byte) — kullanıcı indirme kartı görüyor"
    )


# ============ GUI PRIMITIVES ============

@tool(
    "click",
    "GÖRÜNTÜ piksellerinde tıklama yapar — son screenshot'ın ölçeğine göre otomatik gerçek ekran pikseline çevrilir. button: 'left' (varsayılan), 'right', 'middle'. double=true ise çift tıklar. Tıklamadan sonra UI değiştiyse yeni screenshot al.",
    {"x": int, "y": int, "button": str, "double": bool},
)
async def click(args):
    img_x = int(args.get("x", 0))
    img_y = int(args.get("y", 0))
    rx, ry = scale_to_screen(img_x, img_y)
    button = args.get("button", "left")
    is_double = bool(args.get("double", False))
    try:
        if is_double:
            pyautogui.doubleClick(x=rx, y=ry, _pause=False)
        else:
            pyautogui.click(x=rx, y=ry, button=button, _pause=False)
        return _tool_ok(
            f"görüntü ({img_x},{img_y}) → ekran ({rx},{ry}) "
            f"{'çift' if is_double else button} tık"
        )
    except Exception as e:
        return _tool_err(str(e))


@tool(
    "type_text",
    "Aktif pencereye/uygulamaya klavyeden metin yazar. Türkçe karakterler desteklenir. Önce hedef alana tıkladığından emin ol (örn. arama kutusu, mesaj kutusu).",
    {"text": str},
)
async def type_text_tool(args):
    text = str(args.get("text", ""))
    if not text:
        return _tool_err("boş metin")
    try:
        type_unicode(text)
        return _tool_ok(f"yazıldı ({len(text)} karakter)")
    except Exception as e:
        return _tool_err(str(e))


@tool(
    "press_key",
    "Tek bir özel tuş basar. Kullanılabilen tuşlar: enter, tab, escape, backspace, delete, space, up, down, left, right, home, end, pageup, pagedown, f1-f12, capslock, shift, ctrl, alt, win.",
    {"key": str},
)
async def press_key_tool(args):
    key = str(args.get("key", "")).lower().strip()
    if not key:
        return _tool_err("boş tuş")
    try:
        pyautogui.press(key, _pause=False)
        return _tool_ok(key)
    except Exception as e:
        return _tool_err(str(e))


@tool(
    "hotkey",
    "Klavye kısayolu çalıştırır. keys: tuş listesi (örn. ['ctrl','c'] veya ['win','d'] veya ['alt','tab']).",
    {"keys": list},
)
async def hotkey_tool(args):
    keys = args.get("keys", [])
    if not isinstance(keys, list) or not keys:
        return _tool_err("geçersiz tuş listesi")
    try:
        pyautogui.hotkey(*keys, _pause=False)
        return _tool_ok("+".join(keys))
    except Exception as e:
        return _tool_err(str(e))


@tool(
    "scroll",
    "Mevcut cursor konumunda dikey scroll yapar. amount: pozitif = yukarı, negatif = aşağı (örn. 5, -10).",
    {"amount": int},
)
async def scroll_tool(args):
    amount = int(args.get("amount", 0))
    try:
        native_scroll(dy=amount * 120)
        return _tool_ok(f"scroll {amount}")
    except Exception as e:
        return _tool_err(str(e))


@tool(
    "drag",
    "GÖRÜNTÜ piksellerinde drag-drop. Koordinatlar son screenshot'a göre otomatik ölçeklenir. Dosya taşıma, metin seçme, slider gibi işlemler için.",
    {"from_x": int, "from_y": int, "to_x": int, "to_y": int},
)
async def drag_tool(args):
    fx, fy = scale_to_screen(int(args.get("from_x", 0)), int(args.get("from_y", 0)))
    tx, ty = scale_to_screen(int(args.get("to_x", 0)), int(args.get("to_y", 0)))
    try:
        pyautogui.moveTo(fx, fy, _pause=False)
        pyautogui.dragTo(tx, ty, duration=0.3, _pause=False)
        return _tool_ok(f"ekran ({fx},{fy}) → ({tx},{ty}) sürüklendi")
    except Exception as e:
        return _tool_err(str(e))


@tool(
    "wait",
    "Belirtilen saniye kadar bekler. Uygulama yüklenmesi, animasyon, sayfa açılması için kullan. seconds: 0.1 - 10 arası önerilir.",
    {"seconds": float},
)
async def wait_tool(args):
    secs = float(args.get("seconds", 1.0))
    secs = max(0.05, min(secs, 15))
    await asyncio.sleep(secs)
    return _tool_ok(f"{secs}s beklendi")


# ============ APP LAUNCHER ============

@tool(
    "open_app",
    "Bir uygulamayı veya URL'yi açar. name: 'whatsapp', 'chrome', 'spotify', 'notepad', 'discord', 'settings' gibi. URL için url parametresi: 'https://web.whatsapp.com'. Birden fazla yöntem sırayla denenir: focus → exe → URI → AUMID → Win+search → web fallback. Açıldıktan sonra mcp__kontrol__wait(1-2) çağır.",
    {"name": str, "url": str},
)
async def open_app_tool(args):
    import os as _os

    name = str(args.get("name", "")).strip()
    url = str(args.get("url", "")).strip()

    # URL: hand off to default browser
    if url:
        try:
            _os.startfile(url)
            return _tool_ok(f"{url} açıldı")
        except Exception as e:
            return _tool_err(f"URL açılamadı: {e}")

    if not name:
        return _tool_err("name veya url gerekli")

    lname = name.lower()

    # 0) Already open? Focus it.
    if wa.try_focus_existing(name):
        return _tool_ok(f"'{name}' zaten açıktı, öne getirildi")

    # Strategies in priority order. First success wins.
    strategies = [
        ("known_exe",   lambda: wa.launch_known_exe(lname)),
        ("known_uri",   lambda: wa.launch_known_uri(lname)),
        ("aumid",       lambda: wa.launch_aumid(name)),
        ("generic_uri", lambda: wa.launch_generic_uri(lname)),
        ("plain_exe",   lambda: wa.launch_plain_exe(name)),
    ]
    tried = []
    for label, strategy in strategies:
        msg = strategy()
        tried.append(label)
        if msg:
            return _tool_ok(msg)

    tried.append("winsearch")
    msg = await wa.launch_winsearch(name)
    if msg:
        return _tool_ok(msg)

    tried.append("web")
    msg = wa.launch_web_fallback(lname)
    if msg:
        return _tool_ok(msg)

    return _tool_err(f"hiçbir yöntem çalışmadı (denenen: {', '.join(tried)})")


# ============ OCR (Windows native) ============

@tool(
    "find_text",
    "Ekrandaki bir yazıyı arar, koordinatlarını GÖRÜNTÜ piksellerinde döner (click tool'una direkt verebilirsin). Vision'a gerek kalmadan hızlı buton/link bulma. query: tam veya kısmi metin (case-insensitive).",
    {"query": str},
)
async def find_text_tool(args):
    query = str(args.get("query", "")).strip().lower()
    if not query:
        return _tool_err("boş arama")
    try:
        img = fast_grab()
        sw, sh = img.size
        img.thumbnail((1920, 1080))
        iw, ih = img.size
        # Update scale so subsequent click() still maps correctly.
        screenshot_scale.update({
            "sx": sw / iw if iw else 1.0,
            "sy": sh / ih if ih else 1.0,
            "sw": sw, "sh": sh, "iw": iw, "ih": ih,
        })

        from winsdk.windows.graphics.imaging import BitmapDecoder
        from winsdk.windows.media.ocr import OcrEngine
        from winsdk.windows.storage.streams import (
            DataWriter, InMemoryRandomAccessStream,
        )
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        png_bytes = buf.getvalue()

        stream = InMemoryRandomAccessStream()
        writer = DataWriter(stream)
        writer.write_bytes(png_bytes)
        await writer.store_async()
        await writer.flush_async()
        writer.detach_stream()
        stream.seek(0)

        decoder = await BitmapDecoder.create_async(stream)
        bitmap = await decoder.get_software_bitmap_async()

        engine = OcrEngine.try_create_from_user_profile_languages()
        if engine is None:
            from winsdk.windows.globalization import Language
            for lang_code in ("tr-TR", "en-US", "en"):
                try:
                    engine = OcrEngine.try_create_from_language(Language(lang_code))
                    if engine is not None:
                        break
                except Exception:
                    continue
        if engine is None:
            return _tool_err(
                "OCR motoru bulunamadı (Windows OCR dil paketi kurulu değil olabilir)"
            )

        result = await engine.recognize_async(bitmap)

        matches = []
        for line in result.lines:
            for word in line.words:
                if query in word.text.lower():
                    rect = word.bounding_rect
                    matches.append({
                        "text": word.text,
                        "x": int(rect.x + rect.width / 2),
                        "y": int(rect.y + rect.height / 2),
                        "w": int(rect.width),
                        "h": int(rect.height),
                    })
            line_text = " ".join(w.text for w in line.words).lower()
            if query in line_text and not any(
                m["text"].lower() == line_text for m in matches
            ):
                xs = [w.bounding_rect.x for w in line.words]
                ys = [w.bounding_rect.y for w in line.words]
                ws = [w.bounding_rect.x + w.bounding_rect.width for w in line.words]
                hs = [w.bounding_rect.y + w.bounding_rect.height for w in line.words]
                if xs:
                    matches.append({
                        "text": " ".join(w.text for w in line.words),
                        "x": int((min(xs) + max(ws)) / 2),
                        "y": int((min(ys) + max(hs)) / 2),
                        "w": int(max(ws) - min(xs)),
                        "h": int(max(hs) - min(ys)),
                        "line": True,
                    })

        if not matches:
            return {"content": [{"type": "text", "text": f"'{query}' bulunamadı"}]}
        # Exact word matches first, then line matches.
        matches.sort(key=lambda m: (m.get("line", False),
                                    -len(query) / max(len(m["text"]), 1)))
        lines_out = [f"'{query}' için {len(matches)} eşleşme:"]
        for i, m in enumerate(matches[:10]):
            lines_out.append(
                f"{i+1}. \"{m['text']}\" → ({m['x']}, {m['y']}) [{m['w']}x{m['h']}]"
            )
        return {"content": [{"type": "text", "text": "\n".join(lines_out)}]}
    except Exception as e:
        return _tool_err(f"OCR: {e}")


# ============ WINDOW MANAGEMENT ============

@tool(
    "list_windows",
    "Açık tüm pencereleri listeler. Her pencerenin başlığı, process adı ve handle'ı döner. Hangi uygulamanın açık olduğunu hızlıca bilmek için.",
    {},
)
async def list_windows_tool(args):
    try:
        from pywinauto import Desktop
        wins = Desktop(backend="uia").windows()
        out = []
        for w in wins:
            try:
                title = w.window_text()
                if not title or not w.is_visible():
                    continue
                rect = w.rectangle()
                out.append(f'- "{title}" [{rect.width()}x{rect.height()}]')
            except Exception:
                continue
        if not out:
            return {"content": [{"type": "text", "text": "Görünür pencere yok"}]}
        return {"content": [{"type": "text", "text": "Açık pencereler:\n" + "\n".join(out[:30])}]}
    except Exception as e:
        return _tool_err(str(e))


@tool(
    "focus_window",
    "Başlığında verilen metni içeren pencereyi öne getirir (kısmi eşleşme, case-insensitive). Bir uygulamayı açtıktan sonra ya da minimize'dan kaldırmak için.",
    {"title": str},
)
async def focus_window_tool(args):
    needle = str(args.get("title", "")).strip().lower()
    if not needle:
        return _tool_err("boş başlık")
    try:
        from pywinauto import Desktop
        for w in Desktop(backend="uia").windows():
            try:
                title = w.window_text()
                if needle in (title or "").lower():
                    w.set_focus()
                    return _tool_ok(f'"{title}" öne getirildi')
            except Exception:
                continue
        return {"content": [{"type": "text", "text": f'"{needle}" başlıklı pencere bulunamadı'}]}
    except Exception as e:
        return _tool_err(str(e))


@tool(
    "get_active_window",
    "Şu an aktif (öndeki) pencerenin başlığını döner. Bir işlemden sonra hangi uygulamada olduğunu doğrulamak için.",
    {},
)
async def get_active_window_tool(args):
    try:
        import ctypes as _c
        u = _c.windll.user32
        hwnd = u.GetForegroundWindow()
        length = u.GetWindowTextLengthW(hwnd)
        buf = _c.create_unicode_buffer(length + 1)
        u.GetWindowTextW(hwnd, buf, length + 1)
        return {"content": [{"type": "text", "text": f'Aktif: "{buf.value}"'}]}
    except Exception as e:
        return _tool_err(str(e))


# ============ MCP SERVER ASSEMBLY ============

kontrol_mcp = create_sdk_mcp_server(
    name="kontrol",
    version="1.2.0",
    tools=[
        # vision
        take_screenshot,
        take_region_screenshot_tool,
        # file share
        share_file,
        # gui primitives
        click,
        type_text_tool,
        press_key_tool,
        hotkey_tool,
        scroll_tool,
        drag_tool,
        wait_tool,
        # launcher
        open_app_tool,
        # ocr
        find_text_tool,
        # window management
        list_windows_tool,
        focus_window_tool,
        get_active_window_tool,
    ],
)


# Tool names exposed via the kontrol MCP server — used by chat.py allowed_tools.
KONTROL_ALLOWED_TOOLS = [
    "mcp__kontrol__take_screenshot",
    "mcp__kontrol__take_region_screenshot",
    "mcp__kontrol__share_file",
    "mcp__kontrol__click",
    "mcp__kontrol__type_text",
    "mcp__kontrol__press_key",
    "mcp__kontrol__hotkey",
    "mcp__kontrol__scroll",
    "mcp__kontrol__drag",
    "mcp__kontrol__wait",
    "mcp__kontrol__open_app",
    "mcp__kontrol__find_text",
    "mcp__kontrol__list_windows",
    "mcp__kontrol__focus_window",
    "mcp__kontrol__get_active_window",
]
