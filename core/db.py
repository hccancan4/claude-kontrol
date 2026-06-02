"""SQLite schema + thin helpers.

Tables: conversations, messages, usage_log, macros, shares, push_tokens.
init_db() runs on module import to ensure schema exists and migrate if needed.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Optional

from .config import DB_PATH


def db():
    """New SQLite connection with row_factory set. Use with `with db() as conn:`."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL DEFAULT 'Yeni Sohbet',
                claude_session_id TEXT,
                pinned INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT,
                tool_calls TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS usage_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT,
                model TEXT,
                input_tokens INTEGER DEFAULT 0,
                output_tokens INTEGER DEFAULT 0,
                cache_read_tokens INTEGER DEFAULT 0,
                cache_write_tokens INTEGER DEFAULT 0,
                cost_usd REAL DEFAULT 0,
                num_turns INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS macros (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                icon TEXT NOT NULL DEFAULT '⚡',
                prompt TEXT NOT NULL,
                position INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS shares (
                token TEXT PRIMARY KEY,
                path TEXT NOT NULL,
                filename TEXT NOT NULL,
                size INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                expires_at INTEGER NOT NULL,
                accessed_count INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS push_tokens (
                token TEXT PRIMARY KEY,
                platform TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        # Migration: ensure `pinned` column exists for older DBs
        try:
            conn.execute(
                "ALTER TABLE conversations ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0"
            )
        except sqlite3.OperationalError:
            pass


# ============ Message / conversation helpers ============

def save_message(conv_id: str, role: str, content: Optional[str], tool_calls=None):
    with db() as conn:
        conn.execute(
            "INSERT INTO messages (conversation_id, role, content, tool_calls) "
            "VALUES (?, ?, ?, ?)",
            (conv_id, role, content, json.dumps(tool_calls) if tool_calls else None),
        )
        conn.execute(
            "UPDATE conversations SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (conv_id,),
        )


def get_or_create_conv(conv_id: Optional[str] = None) -> dict:
    if conv_id:
        with db() as conn:
            row = conn.execute(
                "SELECT * FROM conversations WHERE id = ?", (conv_id,)
            ).fetchone()
            if row:
                return dict(row)

    new_id = str(uuid.uuid4())
    with db() as conn:
        conn.execute("INSERT INTO conversations (id) VALUES (?)", (new_id,))
    return {"id": new_id, "claude_session_id": None, "title": "Yeni Sohbet"}


def update_session_id(conv_id: str, session_id: str):
    with db() as conn:
        conn.execute(
            "UPDATE conversations SET claude_session_id = ? WHERE id = ?",
            (session_id, conv_id),
        )


def update_title(conv_id: str, title: str):
    with db() as conn:
        conn.execute(
            "UPDATE conversations SET title = ? WHERE id = ?",
            (title[:50], conv_id),
        )


def save_usage(conv_id: str, model: Optional[str], usage_dict, cost_usd, num_turns):
    if not usage_dict:
        usage_dict = {}
    with db() as conn:
        conn.execute(
            """INSERT INTO usage_log
               (conversation_id, model, input_tokens, output_tokens,
                cache_read_tokens, cache_write_tokens, cost_usd, num_turns)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                conv_id,
                model or "unknown",
                int(usage_dict.get("input_tokens", 0) or 0),
                int(usage_dict.get("output_tokens", 0) or 0),
                int(usage_dict.get("cache_read_input_tokens", 0) or 0),
                int(usage_dict.get("cache_creation_input_tokens", 0) or 0),
                float(cost_usd or 0),
                int(num_turns or 0),
            ),
        )


# Initialize schema on import
init_db()
