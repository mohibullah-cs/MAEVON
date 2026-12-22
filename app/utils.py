"""Small shared helpers."""
from __future__ import annotations

import os
import re
import unicodedata
from datetime import datetime, timedelta, timezone

from flask import jsonify

_SECRET_RE = re.compile(r"(gsk_[A-Za-z0-9]{6,})|(Bearer\s+[A-Za-z0-9._\-]{8,})", re.I)


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def days_ago_iso(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT00:00:00Z")


def api_error(message: str, status: int = 400, code: str = "bad_request", **extra):
    payload = {"error": {"message": message, "code": code}}
    payload["error"].update(extra)
    return jsonify(payload), status


def redact(text: str) -> str:
    return _SECRET_RE.sub("[redacted]", text)


def clean_filename(name: str | None) -> str:
    """Return a safe display name (never used as a path)."""
    name = (name or "").replace("\\", "/").split("/")[-1]
    name = unicodedata.normalize("NFC", name)
    name = "".join(ch for ch in name if ch.isprintable() and ch not in '<>:"|?*')
    name = name.strip(" .")
    return name[:200] or "document"


def extension_of(name: str) -> str:
    return os.path.splitext(name)[1].lower()


def make_title(text: str, limit: int = 52) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text:
        return "New conversation"
    first = re.split(r"(?<=[.?!])\s", text, maxsplit=1)[0]
    if len(first) <= limit:
        return first.rstrip(".")
    cut = first[:limit].rsplit(" ", 1)[0] or first[:limit]
    return cut.rstrip(",;: ") + "…"


def human_size(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} B"
