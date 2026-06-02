"""The /chat SSE endpoint.

Bridges incoming user messages to the Claude Agent SDK and streams the result
back to the phone as Server-Sent Events. Also intercepts the `share_file` tool
call to register a download token in the `shares` table and emit a special
`share` event so the UI can render a download card.

Stream events emitted (one JSON object per `data:` line):
  - {type: "conversation_id", id}     — first event, lets the UI persist the id
  - {type: "model", model}            — model name (Sonnet/Haiku/Opus)
  - {type: "text", text}              — assistant token chunks
  - {type: "tool", name, input}       — generic tool call preview
  - {type: "share", token, filename, size} — share_file download card
  - {type: "title", title}            — auto-generated title on first msg
  - {type: "done"}                    — final
  - {type: "error", message}          — on failure
"""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ResultMessage,
    SystemMessage,
    TextBlock,
    ToolUseBlock,
    query,
)
from fastapi import APIRouter, Cookie, Request
from fastapi.responses import StreamingResponse

from .auth import require_auth
from .config import WORKING_DIR
from .db import (
    db,
    get_or_create_conv,
    save_message,
    save_usage,
    update_session_id,
    update_title,
)
from .tools import KONTROL_ALLOWED_TOOLS, kontrol_mcp


router = APIRouter()


# Built-in Claude tools we expose alongside the kontrol MCP set.
_BUILTIN_ALLOWED = [
    "Bash", "Read", "Write", "Edit", "Glob", "Grep", "WebFetch", "WebSearch",
]


_SYSTEM_PROMPT = (
    "Sen kullanıcının Windows bilgisayarını uzaktan kontrol eden asistansın. "
    "Türkçe, kısa, net cevap verirsin.\n\n"
    "## Çok Adımlı GUI Görevleri (WhatsApp mesajı, Gmail, vs.)\n"
    "**Hızlı ve kararlı ol.** Aşırı doğrulama yapma — kullanıcı vakit kaybetmeni istemez. "
    "Tipik mesaj-gönderme akışı 5-7 tool çağrısında biter, screenshot her adımda gerekmez.\n\n"
    "Önerilen iskelet:\n"
    "1. **Aç**: mcp__kontrol__open_app (name veya url)\n"
    "2. **Tek wait**: mcp__kontrol__wait(1.5-2)\n"
    "3. **Tek başlangıç screenshot'ı**: mcp__kontrol__take_screenshot — durumu anla (giriş ekranı? hangi sohbet açık?)\n"
    "4. **Aksiyonları zincirle**: click → kısa wait (0.4-0.6) → type_text → press_key('enter')\n"
    "   - Aralarda screenshot ALMA — UI'ın deterministik tepki vereceğini varsay\n"
    "5. **Sadece bir başarısızlık şüphesi varsa** (popup, beklenmeyen ekran) yeniden screenshot al\n\n"
    "Ne zaman screenshot AL: belirsizlik var (login? hangi sohbet?), kullanıcı 'doğrula' dedi, "
    "veya iki tool çağrısı arka arkaya hata döndürdü.\n"
    "Ne zaman screenshot ALMA: emin olduğun tıklamadan sonra, type_text sonrası, enter sonrası — UI render etti varsay.\n\n"
    "Tool'lar:\n"
    "- mcp__kontrol__click {x, y, button, double}\n"
    "- mcp__kontrol__type_text {text}\n"
    "- mcp__kontrol__press_key {key}\n"
    "- mcp__kontrol__hotkey {keys}\n"
    "- mcp__kontrol__scroll {amount}\n"
    "- mcp__kontrol__find_text {query} — vision yerine hızlı metin arama\n"
    "- mcp__kontrol__list_windows / focus_window / get_active_window\n\n"
    "## Hızlandırma İpuçları (HER ZAMAN screenshot'a düşme)\n"
    "- **mcp__kontrol__find_text {query}**: Bir buton/link metnini bulmak için ÖNCE bunu dene. "
    "Vision'a gerek kalmadan koordinat döner — 2-3 saniye tasarruf sağlar. "
    "Ör: find_text('Gönder') sonra click(o koordinat).\n"
    "- **mcp__kontrol__list_windows**: 'Hangi uygulama açık?' için screenshot yerine bunu kullan.\n"
    "- **mcp__kontrol__focus_window {title}**: Bir uygulamayı öne getirmek için (ekran açıkken).\n"
    "- **mcp__kontrol__get_active_window**: İşlem sonrası 'doğru appde miyim?' kontrolü.\n"
    "- **mcp__kontrol__take_region_screenshot**: Tam ekran yerine sadece bir bölgeyi görmek (popup, küçük detay) — daha hızlı + ucuz.\n\n"
    "## Masaüstü / OneDrive\n"
    "Bu makinede masaüstü iki yerde olabilir: `C:\\\\Users\\\\PC\\\\Desktop` (lokal) ve "
    "`C:\\\\Users\\\\PC\\\\OneDrive\\\\Masaüstü` (OneDrive yönlendirilmiş eski masaüstü). "
    "Kullanıcı 'masaüstüne kaydet' dediğinde dosyayı **iki yola da** yaz (kopyala) ki kullanıcı "
    "hangisinde bakarsa görsün. Tek yola yazmak isteniyorsa kullanıcıya hangisi diye sor.\n\n"
    "## İpuçları\n"
    "- WhatsApp Web/Gmail genelde browser'da açık. Tarayıcıyı open_app('chrome') ile aç, sonra URL'ye git.\n"
    "- Yeni sekme açmak için Ctrl+T hotkey, adres çubuğuna gitmek için Ctrl+L\n"
    "- Login gerekirse kullanıcıya sor — şifre/2FA kullanıcı tarafından girilmeli\n"
    "- Bir click sonrası mutlaka kısa wait (0.3-0.8s) sonra screenshot/find_text — UI render etsin\n"
    "- Pixel koordinatları GÖRÜNTÜ piksellerinde, sunucu otomatik ölçekler\n"
    "- Bir dosyayı SPESİFİK uygulamada açmak için Bash kullan: `notepad.exe \"C:\\\\path\\\\to\\\\file.txt\"`. "
    "Çift tıkla mantığı (`os.startfile`) sistemin default ilişkilendirmesini kullanır (.txt için WPS gibi). "
    "Notepad istiyorsan exe ile aç.\n\n"
    "## Diğer Yetenekler\n"
    "- Dosya/komut işlemleri için Bash, Read, Write, Edit kullan\n"
    "- Web bilgisi için WebFetch, WebSearch\n"
    "- Kullanıcıya dosya GÖNDERMEK için mcp__kontrol__share_file (path = TAM dosya yolu, "
    "örn. C:\\\\Users\\\\PC\\\\Desktop\\\\rapor.pdf). Sohbette indirme kartı görür."
)


def _register_share(raw_path: str) -> tuple[dict | None, str | None]:
    """Validate path and insert into `shares`. Returns (share_data, err)."""
    cleaned = (raw_path or "").strip().strip('"').strip("'")
    p = Path(cleaned)
    try:
        p = p.expanduser().resolve()
    except Exception:
        pass
    if not p.exists() or not p.is_file():
        return None, f"Dosya bulunamadı: {p}"
    try:
        token = uuid.uuid4().hex[:16]
        size = p.stat().st_size
        with db() as conn:
            conn.execute(
                "INSERT INTO shares (token, path, filename, size, expires_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (token, str(p), p.name, size, int(time.time()) + 24 * 3600),
            )
        return {"token": token, "filename": p.name, "size": size}, None
    except Exception as e:
        return None, str(e)


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event)}\n\n"


@router.post("/chat")
async def chat(request: Request, auth: str = Cookie(default=None)):
    require_auth(auth)

    data = await request.json()
    user_message = data.get("message", "")
    conv_id = data.get("conversation_id")
    attached = data.get("attached_files", [])
    # "haiku" / "sonnet" / "opus" / "" (default)
    model_pref = (data.get("model") or "").strip()

    conv = get_or_create_conv(conv_id)
    is_new = conv.get("claude_session_id") is None

    prompt = user_message
    if attached:
        prompt += "\n\n[Telefondan yüklenen dosyalar:]\n"
        for f in attached:
            prompt += f"- {f['path']} ({f['name']})\n"

    save_message(conv["id"], "user", user_message)

    async def event_stream():
        nonlocal is_new
        options = ClaudeAgentOptions(
            permission_mode="bypassPermissions",
            cwd=WORKING_DIR,
            mcp_servers={"kontrol": kontrol_mcp},
            allowed_tools=_BUILTIN_ALLOWED + KONTROL_ALLOWED_TOOLS,
            system_prompt=_SYSTEM_PROMPT,
            resume=conv.get("claude_session_id") if not is_new else None,
        )
        # Inject model preference — try multiple SDK attribute names so we
        # don't break if the SDK renames the field.
        if model_pref:
            for attr in ("model", "model_name"):
                try:
                    setattr(options, attr, model_pref)
                    break
                except Exception:
                    continue

        ai_text = ""
        ai_tools: list[dict] = []
        current_model: str | None = None
        first_message = is_new

        try:
            yield _sse({"type": "conversation_id", "id": conv["id"]})

            async for message in query(prompt=prompt, options=options):
                if isinstance(message, SystemMessage):
                    if hasattr(message, "data") and isinstance(message.data, dict):
                        sid = message.data.get("session_id")
                        if sid and is_new:
                            update_session_id(conv["id"], sid)
                            is_new = False
                        model = message.data.get("model")
                        if model:
                            current_model = model
                            yield _sse({"type": "model", "model": model})

                elif isinstance(message, AssistantMessage):
                    if hasattr(message, "model") and message.model:
                        current_model = message.model
                    for block in message.content:
                        if isinstance(block, TextBlock):
                            ai_text += block.text
                            yield _sse({"type": "text", "text": block.text})
                        elif isinstance(block, ToolUseBlock):
                            # share_file: register download + emit share card
                            if "share_file" in (block.name or ""):
                                share_data, share_err = _register_share(
                                    str(block.input.get("path", ""))
                                )
                                if share_data:
                                    ai_tools.append({
                                        "name": "share_file",
                                        "input": share_data["filename"],
                                        "share": share_data,
                                    })
                                    yield _sse({"type": "share", **share_data})
                                    continue
                                # On failure fall through with the error so the
                                # phone-side debugger can show what went wrong.
                                preview = (
                                    f"share_file ERROR: {share_err}"
                                    if share_err
                                    else json.dumps(block.input, ensure_ascii=False)[:300]
                                )
                                ai_tools.append({"name": block.name, "input": preview})
                                yield _sse({
                                    "type": "tool", "name": block.name, "input": preview,
                                })
                                continue

                            preview = json.dumps(block.input, ensure_ascii=False)[:300]
                            ai_tools.append({"name": block.name, "input": preview})
                            yield _sse({
                                "type": "tool", "name": block.name, "input": preview,
                            })

                elif isinstance(message, ResultMessage):
                    save_usage(
                        conv["id"],
                        current_model,
                        getattr(message, "usage", None),
                        getattr(message, "total_cost_usd", 0),
                        getattr(message, "num_turns", 0),
                    )

            save_message(conv["id"], "assistant", ai_text, ai_tools)

            if first_message and user_message:
                title = user_message[:50]
                update_title(conv["id"], title)
                yield _sse({"type": "title", "title": title})

            yield _sse({"type": "done"})
        except Exception as e:
            yield _sse({"type": "error", "message": str(e)})

    return StreamingResponse(event_stream(), media_type="text/event-stream")
