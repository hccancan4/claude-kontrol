"""Configuration: env vars, paths, runtime constants.

Loaded once at import. Values come from `.env` (via python-dotenv if present)
or process environment, falling back to hardcoded defaults.
"""
from __future__ import annotations

import os
from pathlib import Path

# Load .env (silently no-op if dotenv not installed or file missing)
try:
    from dotenv import load_dotenv  # type: ignore
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except Exception:
    pass


APP_VERSION = "1.0"

# Login password. Override with the KONTROL_PASSWORD env var (see .env.example).
# The "change-me" default is intentionally insecure so an unconfigured instance
# is not silently exposed — set a strong password before exposing the server.
PASSWORD: str = os.environ.get("KONTROL_PASSWORD", "change-me")
PORT: int = int(os.environ.get("KONTROL_PORT", "5000"))
WORKING_DIR: str = (
    os.environ.get("KONTROL_WORKING_DIR", "").strip() or str(Path.home())
)
MAX_LOGIN_ATTEMPTS: int = int(os.environ.get("KONTROL_MAX_LOGIN_ATTEMPTS", "5"))
LOGIN_BLOCK_MINUTES: int = int(os.environ.get("KONTROL_LOGIN_BLOCK_MINUTES", "15"))

# Paths
BASE_DIR: Path = Path(__file__).resolve().parent.parent
STATIC_DIR: Path = BASE_DIR / "static"
DB_PATH: Path = BASE_DIR / "data.db"
UPLOADS_DIR: Path = BASE_DIR / "uploads"
UPLOADS_DIR.mkdir(exist_ok=True)
