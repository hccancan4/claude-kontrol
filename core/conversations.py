"""HTTP routes for conversations, messages, macros, stats.

Endpoints:
    GET    /conversations[?q=...]       — list (with optional title/content search)
    GET    /conversations/{id}          — full conversation w/ messages
    DELETE /conversations/{id}          — delete one
    DELETE /conversations               — delete all
    PUT    /conversations/{id}/pin      — toggle pin
    PUT    /conversations/{id}/title    — rename
    POST   /conversations/{id}/regenerate — drop last AI msg + last user msg
                                            (caller resends user msg fresh)

    DELETE /messages/{id}               — delete one (optional `also_after=true`
                                            cascade clears later msgs too)
    PUT    /messages/{id}               — edit content; later msgs deleted, session
                                            forked

    GET    /macros                      — list saved routines
    POST   /macros                      — create
    PUT    /macros/{id}                 — update
    DELETE /macros/{id}                 — delete

    GET    /stats                       — model + window/today/all-time usage
"""
from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Cookie, HTTPException, Request

from .auth import require_auth
from .db import db


router = APIRouter()


# ---- Conversations ----

@router.get("/conversations")
async def list_conversations(q: str = "", auth: str = Cookie(default=None)):
    require_auth(auth)
    with db() as conn:
        if q:
            like = f"%{q}%"
            rows = conn.execute(
                """SELECT DISTINCT c.id, c.title, c.updated_at, c.pinned
                   FROM conversations c
                   LEFT JOIN messages m ON m.conversation_id = c.id
                   WHERE c.title LIKE ? OR m.content LIKE ?
                   ORDER BY c.pinned DESC, c.updated_at DESC LIMIT 100""",
                (like, like),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, title, updated_at, pinned FROM conversations "
                "ORDER BY pinned DESC, updated_at DESC LIMIT 100"
            ).fetchall()
    return [dict(r) for r in rows]


@router.get("/conversations/{conv_id}")
async def get_conversation(conv_id: str, auth: str = Cookie(default=None)):
    require_auth(auth)
    with db() as conn:
        conv = conn.execute(
            "SELECT * FROM conversations WHERE id = ?", (conv_id,)
        ).fetchone()
        if not conv:
            raise HTTPException(404, "not found")
        msgs = conn.execute(
            "SELECT id, role, content, tool_calls FROM messages "
            "WHERE conversation_id = ? ORDER BY id",
            (conv_id,),
        ).fetchall()
    return {
        "id": conv["id"],
        "title": conv["title"],
        "pinned": bool(conv["pinned"]),
        "messages": [
            {
                "id": m["id"],
                "role": m["role"],
                "content": m["content"] or "",
                "tool_calls": json.loads(m["tool_calls"]) if m["tool_calls"] else [],
            }
            for m in msgs
        ],
    }


@router.put("/conversations/{conv_id}/pin")
async def toggle_pin(conv_id: str, auth: str = Cookie(default=None)):
    require_auth(auth)
    with db() as conn:
        conn.execute(
            "UPDATE conversations SET pinned = 1 - pinned WHERE id = ?", (conv_id,)
        )
        row = conn.execute(
            "SELECT pinned FROM conversations WHERE id = ?", (conv_id,)
        ).fetchone()
    return {"pinned": bool(row["pinned"]) if row else False}


@router.put("/conversations/{conv_id}/title")
async def rename_conversation(
    conv_id: str, request: Request, auth: str = Cookie(default=None)
):
    require_auth(auth)
    data = await request.json()
    title = (data.get("title") or "").strip()[:80]
    if not title:
        raise HTTPException(400, "empty title")
    with db() as conn:
        conn.execute(
            "UPDATE conversations SET title = ? WHERE id = ?", (title, conv_id)
        )
    return {"ok": True, "title": title}


@router.delete("/conversations/{conv_id}")
async def delete_conversation(conv_id: str, auth: str = Cookie(default=None)):
    require_auth(auth)
    with db() as conn:
        conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conv_id,))
        conn.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))
    return {"ok": True}


@router.delete("/conversations")
async def delete_all_conversations(auth: str = Cookie(default=None)):
    require_auth(auth)
    with db() as conn:
        conn.execute("DELETE FROM messages")
        conn.execute("DELETE FROM conversations")
    return {"ok": True}


# ---- Messages ----

@router.delete("/messages/{message_id}")
async def delete_message(
    message_id: int,
    also_after: bool = False,
    auth: str = Cookie(default=None),
):
    require_auth(auth)
    with db() as conn:
        msg = conn.execute(
            "SELECT id, conversation_id FROM messages WHERE id = ?", (message_id,)
        ).fetchone()
        if not msg:
            raise HTTPException(404, "not found")
        if also_after:
            conn.execute(
                "DELETE FROM messages WHERE conversation_id = ? AND id >= ?",
                (msg["conversation_id"], message_id),
            )
            # Fork the Claude session so the resumed conversation matches our DB.
            conn.execute(
                "UPDATE conversations SET claude_session_id = NULL WHERE id = ?",
                (msg["conversation_id"],),
            )
        else:
            conn.execute("DELETE FROM messages WHERE id = ?", (message_id,))
    return {"ok": True}


@router.put("/messages/{message_id}")
async def edit_message(
    message_id: int, request: Request, auth: str = Cookie(default=None)
):
    require_auth(auth)
    data = await request.json()
    new_content = data.get("content", "")
    with db() as conn:
        msg = conn.execute(
            "SELECT id, conversation_id, role FROM messages WHERE id = ?",
            (message_id,),
        ).fetchone()
        if not msg:
            raise HTTPException(404, "not found")
        # Edit content; clear later messages; force fresh session for next /chat.
        conn.execute(
            "UPDATE messages SET content = ? WHERE id = ?",
            (new_content, message_id),
        )
        conn.execute(
            "DELETE FROM messages WHERE conversation_id = ? AND id > ?",
            (msg["conversation_id"], message_id),
        )
        conn.execute(
            "UPDATE conversations SET claude_session_id = NULL WHERE id = ?",
            (msg["conversation_id"],),
        )
    return {"ok": True, "conversation_id": msg["conversation_id"]}


@router.post("/conversations/{conv_id}/regenerate")
async def regenerate(conv_id: str, auth: str = Cookie(default=None)):
    """Drop last assistant + last user msg and clear session, so /chat re-sends fresh."""
    require_auth(auth)
    with db() as conn:
        last = conn.execute(
            "SELECT id, role FROM messages WHERE conversation_id = ? "
            "ORDER BY id DESC LIMIT 1",
            (conv_id,),
        ).fetchone()
        if not last:
            raise HTTPException(404, "no messages")
        if last["role"] == "assistant":
            conn.execute("DELETE FROM messages WHERE id = ?", (last["id"],))
        last_user = conn.execute(
            "SELECT id, content FROM messages WHERE conversation_id = ? "
            "AND role = 'user' ORDER BY id DESC LIMIT 1",
            (conv_id,),
        ).fetchone()
        if not last_user:
            raise HTTPException(404, "no user message")
        conn.execute("DELETE FROM messages WHERE id = ?", (last_user["id"],))
        conn.execute(
            "UPDATE conversations SET claude_session_id = NULL WHERE id = ?",
            (conv_id,),
        )
    return {"ok": True, "last_user_message": last_user["content"]}


# ---- Macros ----

@router.get("/macros")
async def list_macros(auth: str = Cookie(default=None)):
    require_auth(auth)
    with db() as conn:
        rows = conn.execute(
            "SELECT id, name, icon, prompt, position FROM macros "
            "ORDER BY position ASC, created_at ASC"
        ).fetchall()
    return [dict(r) for r in rows]


@router.post("/macros")
async def create_macro(request: Request, auth: str = Cookie(default=None)):
    require_auth(auth)
    data = await request.json()
    name = (data.get("name") or "").strip()[:60]
    icon = (data.get("icon") or "⚡").strip()[:8]
    prompt = (data.get("prompt") or "").strip()
    if not name or not prompt:
        raise HTTPException(400, "name and prompt required")
    new_id = str(uuid.uuid4())
    with db() as conn:
        max_pos = conn.execute(
            "SELECT COALESCE(MAX(position), -1) AS p FROM macros"
        ).fetchone()["p"]
        conn.execute(
            "INSERT INTO macros (id, name, icon, prompt, position) "
            "VALUES (?, ?, ?, ?, ?)",
            (new_id, name, icon, prompt, max_pos + 1),
        )
    return {"id": new_id, "name": name, "icon": icon, "prompt": prompt}


@router.put("/macros/{macro_id}")
async def update_macro(
    macro_id: str, request: Request, auth: str = Cookie(default=None)
):
    require_auth(auth)
    data = await request.json()
    name = (data.get("name") or "").strip()[:60]
    icon = (data.get("icon") or "⚡").strip()[:8]
    prompt = (data.get("prompt") or "").strip()
    if not name or not prompt:
        raise HTTPException(400, "name and prompt required")
    with db() as conn:
        conn.execute(
            "UPDATE macros SET name = ?, icon = ?, prompt = ? WHERE id = ?",
            (name, icon, prompt, macro_id),
        )
    return {"ok": True}


@router.delete("/macros/{macro_id}")
async def delete_macro(macro_id: str, auth: str = Cookie(default=None)):
    require_auth(auth)
    with db() as conn:
        conn.execute("DELETE FROM macros WHERE id = ?", (macro_id,))
    return {"ok": True}


# ---- Stats ----

@router.get("/stats")
async def stats(auth: str = Cookie(default=None)):
    require_auth(auth)
    with db() as conn:
        last_model = conn.execute(
            "SELECT model FROM usage_log "
            "WHERE model IS NOT NULL AND model != 'unknown' "
            "ORDER BY id DESC LIMIT 1"
        ).fetchone()

        last_5h = conn.execute(
            """SELECT COUNT(*) AS msgs,
                      COALESCE(SUM(input_tokens),0) AS in_tok,
                      COALESCE(SUM(output_tokens),0) AS out_tok,
                      COALESCE(SUM(cost_usd),0) AS cost
               FROM usage_log
               WHERE created_at >= datetime('now','-5 hours')"""
        ).fetchone()

        today = conn.execute(
            """SELECT COUNT(*) AS msgs,
                      COALESCE(SUM(input_tokens),0) AS in_tok,
                      COALESCE(SUM(output_tokens),0) AS out_tok,
                      COALESCE(SUM(cost_usd),0) AS cost
               FROM usage_log
               WHERE created_at >= datetime('now','start of day')"""
        ).fetchone()

        all_time = conn.execute(
            """SELECT COUNT(*) AS msgs,
                      COALESCE(SUM(input_tokens),0) AS in_tok,
                      COALESCE(SUM(output_tokens),0) AS out_tok,
                      COALESCE(SUM(cost_usd),0) AS cost,
                      COUNT(DISTINCT conversation_id) AS convs
               FROM usage_log"""
        ).fetchone()

        first_in_window = conn.execute(
            """SELECT created_at FROM usage_log
               WHERE created_at >= datetime('now','-5 hours')
               ORDER BY id ASC LIMIT 1"""
        ).fetchone()

    return {
        "model": last_model["model"] if last_model else "—",
        "window_5h": {
            "messages": last_5h["msgs"],
            "input_tokens": last_5h["in_tok"],
            "output_tokens": last_5h["out_tok"],
            "cost_usd": round(last_5h["cost"] or 0, 4),
            "first_at": first_in_window["created_at"] if first_in_window else None,
        },
        "today": {
            "messages": today["msgs"],
            "input_tokens": today["in_tok"],
            "output_tokens": today["out_tok"],
            "cost_usd": round(today["cost"] or 0, 4),
        },
        "all_time": {
            "messages": all_time["msgs"],
            "input_tokens": all_time["in_tok"],
            "output_tokens": all_time["out_tok"],
            "cost_usd": round(all_time["cost"] or 0, 4),
            "conversations": all_time["convs"],
        },
    }
