"""File upload (phone → PC), download share (PC → phone), and push token register.

  POST   /upload                — multipart upload, saved into UPLOADS_DIR
  GET    /d/{token}             — auth-protected download for a registered share
  POST   /push/register         — store FCM device token for future push
"""
from __future__ import annotations

import time
from pathlib import Path

from fastapi import APIRouter, Cookie, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from .auth import require_auth
from .config import UPLOADS_DIR
from .db import db


router = APIRouter()


@router.post("/upload")
async def upload_file(
    file: UploadFile = File(...), auth: str = Cookie(default=None)
):
    require_auth(auth)
    safe_name = "".join(
        c for c in (file.filename or "dosya") if c.isalnum() or c in "._- "
    )
    if not safe_name:
        safe_name = "dosya"
    save_path = UPLOADS_DIR / f"{int(time.time())}_{safe_name}"
    content = await file.read()
    save_path.write_bytes(content)
    return {"path": str(save_path), "name": safe_name, "size": len(content)}


@router.get("/d/{token}")
async def download_share(token: str, auth: str = Cookie(default=None)):
    require_auth(auth)
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM shares WHERE token = ?", (token,)
        ).fetchone()
    if not row:
        raise HTTPException(404, "share not found")
    if row["expires_at"] < int(time.time()):
        raise HTTPException(410, "share expired")
    p = Path(row["path"])
    if not p.exists() or not p.is_file():
        raise HTTPException(404, "file no longer exists")
    with db() as conn:
        conn.execute(
            "UPDATE shares SET accessed_count = accessed_count + 1 WHERE token = ?",
            (token,),
        )
    return FileResponse(p, filename=row["filename"], media_type="application/octet-stream")


@router.post("/push/register")
async def register_push(request: Request, auth: str = Cookie(default=None)):
    require_auth(auth)
    data = await request.json()
    token = (data.get("token") or "").strip()
    platform = (data.get("platform") or "android").strip()
    if not token:
        raise HTTPException(400, "token required")
    with db() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO push_tokens (token, platform) VALUES (?, ?)",
            (token, platform),
        )
    return {"ok": True}
