"""MAEVON configuration: environment loading and default paths.

Secrets (the Groq API key) live in environment variables / the local .env file and are
never stored in the database or returned to the browser.
"""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"

SUPPORTED_EXTENSIONS = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".txt": "txt",
}

DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"


def load_dotenv(path: Path | None = None) -> None:
    """Minimal .env loader (no extra dependency). Existing environment variables win."""
    path = path or ENV_PATH
    if not path.is_file():
        return

    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")

        if key and key not in os.environ:
            os.environ[key] = value


def default_config() -> dict:
    data_dir = Path(
        os.environ.get("MAEVON_DATA_DIR") or BASE_DIR / "data"
    ).resolve()

    max_mb = int(os.environ.get("MAEVON_MAX_UPLOAD_MB", "25"))

    return {
        "DATA_DIR": data_dir,
        "DB_PATH": data_dir / "maevon.db",
        "UPLOAD_DIR": data_dir / "uploads",
        "LOG_DIR": data_dir / "logs",
        "MAX_UPLOAD_MB": max_mb,
        "MAX_UPLOAD_BYTES": max_mb * 1024 * 1024,
        "MAX_CONTENT_LENGTH": max_mb * 1024 * 1024 * 12,
        "SYNC_PROCESSING": False,
        "HOST": os.environ.get("MAEVON_HOST", "127.0.0.1"),
        "PORT": int(os.environ.get("MAEVON_PORT", "5000")),
        "JSON_SORT_KEYS": False,
    }