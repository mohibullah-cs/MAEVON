"""Application settings (stored in SQLite) and API-key handling (stored in .env only)."""
from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

from ..config import ENV_PATH

DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
RETIRED_MODELS = {"llama-3.3-70b-versatile", "llama-3.1-8b-instant"}

ACCENTS = ("violet", "orchid", "indigo")
TEXT_SIZES = ("compact", "default", "comfortable")

DEFAULTS = {
    "user_name": "",
    "model": "",
    "chunk_size": 900,
    "chunk_overlap": 150,
    "top_k": 6,
    "similarity_threshold": 0.18,
    "expand_queries": True,
    "accent": "violet",
    "text_size": "default",
}

_KEY_RE = re.compile(r"^[A-Za-z0-9_\-]{16,256}$")
_MODEL_RE = re.compile(r"^[A-Za-z0-9._\-/:]{1,100}$")


class SettingsError(ValueError):
    pass


def _coerce(key: str, raw):
    d = DEFAULTS[key]
    if isinstance(d, bool):
        if isinstance(raw, bool):
            return raw
        if str(raw).lower() in ("true", "1", "yes", "on"):
            return True
        if str(raw).lower() in ("false", "0", "no", "off"):
            return False
        raise SettingsError(f"'{key}' must be true or false.")
    if isinstance(d, int):
        try:
            return int(raw)
        except (TypeError, ValueError):
            raise SettingsError(f"'{key}' must be a whole number.")
    if isinstance(d, float):
        try:
            return float(raw)
        except (TypeError, ValueError):
            raise SettingsError(f"'{key}' must be a number.")
    return str(raw if raw is not None else "").strip()


def get_settings(conn) -> dict:
    values = dict(DEFAULTS)
    for row in conn.execute("SELECT key, value FROM settings"):
        if row["key"] in DEFAULTS:
            try:
                values[row["key"]] = _coerce(row["key"], row["value"])
            except SettingsError:
                pass

    if values["model"] in RETIRED_MODELS:
        values["model"] = DEFAULT_GROQ_MODEL

    return values


def effective_model(settings: dict) -> str:
    model = (
        settings.get("model")
        or os.environ.get("GROQ_MODEL", "").strip()
        or DEFAULT_GROQ_MODEL
    )
    if model in RETIRED_MODELS:
        return DEFAULT_GROQ_MODEL
    return model


def validate(updates: dict, current: dict) -> dict:
    out: dict = {}
    for key, raw in updates.items():
        if key not in DEFAULTS:
            continue
        out[key] = _coerce(key, raw)

    merged = {**current, **out}

    if "user_name" in out and len(out["user_name"]) > 60:
        raise SettingsError("Name must be 60 characters or fewer.")
    if "model" in out and out["model"] and not _MODEL_RE.match(out["model"]):
        raise SettingsError("Model name contains invalid characters.")
    if not 300 <= merged["chunk_size"] <= 3000:
        raise SettingsError("Chunk size must be between 300 and 3000 characters.")
    if not 0 <= merged["chunk_overlap"] <= merged["chunk_size"] // 2:
        raise SettingsError("Chunk overlap must be between 0 and half the chunk size.")
    if not 1 <= merged["top_k"] <= 15:
        raise SettingsError("Retrieval limit must be between 1 and 15 passages.")
    if not 0.0 <= merged["similarity_threshold"] <= 0.9:
        raise SettingsError("Similarity threshold must be between 0 and 0.9.")
    if merged["accent"] not in ACCENTS:
        raise SettingsError("Unknown accent colour.")
    if merged["text_size"] not in TEXT_SIZES:
        raise SettingsError("Unknown text size.")

    return out


def save_settings(conn, updates: dict) -> dict:
    current = get_settings(conn)
    clean = validate(updates, current)

    for k, v in clean.items():
        conn.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (k, str(v)),
        )

    conn.commit()
    return get_settings(conn)


def mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 10:
        return "•" * len(key)
    return f"{key[:4]}{'•' * 10}{key[-4:]}"


def validate_key(key: str) -> str:
    key = (key or "").strip()
    if not _KEY_RE.match(key):
        raise SettingsError("That doesn't look like a valid API key.")
    return key


def write_env_value(name: str, value: str | None, path: Path | None = None) -> None:
    """Set or remove a value in .env, preserving other lines."""
    path = path or ENV_PATH
    lines: list[str] = []

    if path.is_file():
        lines = path.read_text(encoding="utf-8").splitlines()

    new_line = f"{name}={value}" if value is not None else None
    replaced = False
    result: list[str] = []

    for line in lines:
        if line.split("=", 1)[0].strip() == name:
            if new_line is not None and not replaced:
                result.append(new_line)
            replaced = True
        else:
            result.append(line)

    if new_line is not None and not replaced:
        result.append(new_line)

    fd, tmp = tempfile.mkstemp(
        dir=str(path.parent), prefix=".env.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(result) + "\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)