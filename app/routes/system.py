"""Dashboard, status, settings, sources and suggestions."""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone

from flask import current_app, jsonify, request

from ..config import ENV_PATH, SUPPORTED_EXTENSIONS
from ..db import get_db
from ..services import groq_client
from ..services import settings as svc
from ..services.embeddings import EMBEDDER_NAME
from ..utils import api_error, days_ago_iso
from . import bp

log = logging.getLogger("maevon.system")


def key_locked() -> bool:
    """MAEVON_LOCK_KEY=1: the key comes from .env only and cannot be viewed, changed or removed in the app."""
    return os.environ.get("MAEVON_LOCK_KEY", "").strip().lower() in ("1", "true", "yes")


def _ai_state(settings: dict) -> dict:
    return {
        "key_locked": key_locked(),
        "provider": "Groq",
        "configured": groq_client.is_configured(),
        "model": svc.effective_model(settings),
        "key_hint": "" if key_locked() else svc.mask_key(groq_client.api_key()),
    }


@bp.get("/status")
def status():
    settings = svc.get_settings(get_db())
    return jsonify(ai=_ai_state(settings), settings={k: settings[k] for k in ("user_name", "accent", "text_size")},
                   creator="Mohib Ullah")


@bp.get("/dashboard")
def dashboard():
    db = get_db()
    settings = svc.get_settings(db)
    one = lambda sql, *p: db.execute(sql, p).fetchone()[0]  # noqa: E731
    stats = {
        "documents": one("SELECT COUNT(*) FROM documents"),
        "documents_ready": one("SELECT COUNT(*) FROM documents WHERE status='ready'"),
        "documents_failed": one("SELECT COUNT(*) FROM documents WHERE status='failed'"),
        "documents_processing": one("SELECT COUNT(*) FROM documents WHERE status='processing'"),
        "collections": one("SELECT COUNT(*) FROM collections"),
        "conversations": one("SELECT COUNT(*) FROM conversations"),
        "research_sessions": one("SELECT COUNT(*) FROM research_sessions"),
        "searches_7d": one("SELECT COUNT(*) FROM searches WHERE created_at >= ?", days_ago_iso(6)),
        "searches_total": one("SELECT COUNT(*) FROM searches"),
        "chunks": one("SELECT COUNT(*) FROM chunks"),
        "storage_bytes": one("SELECT COALESCE(SUM(size_bytes),0) FROM documents"),
    }
    days = 14
    since = days_ago_iso(days - 1)
    today = datetime.now(timezone.utc).date()
    labels = [(today - timedelta(days=days - 1 - i)).isoformat() for i in range(days)]

    def series(sql: str):
        counts = {r[0]: r[1] for r in db.execute(sql, (since,))}
        return [counts.get(d, 0) for d in labels]

    activity = {
        "labels": labels,
        "documents": series("SELECT substr(created_at,1,10), COUNT(*) FROM documents WHERE created_at >= ? GROUP BY 1"),
        "collections": series("SELECT substr(created_at,1,10), COUNT(*) FROM collections WHERE created_at >= ? GROUP BY 1"),
        "conversations": series("SELECT substr(created_at,1,10), COUNT(*) FROM conversations WHERE created_at >= ? GROUP BY 1"),
        "searches": series("SELECT substr(created_at,1,10), COUNT(*) FROM searches WHERE created_at >= ? GROUP BY 1"),
        "messages": series("SELECT substr(created_at,1,10), COUNT(*) FROM messages WHERE role='user' AND created_at >= ? GROUP BY 1"),
        "research": series("SELECT substr(created_at,1,10), COUNT(*) FROM research_sessions WHERE created_at >= ? GROUP BY 1"),
    }
    types = {r["file_type"]: r["n"] for r in db.execute("SELECT file_type, COUNT(*) n FROM documents GROUP BY file_type")}
    recent_docs = [dict(r) for r in db.execute(
        "SELECT id, filename, file_type, size_bytes, status, chunk_count, created_at FROM documents ORDER BY id DESC LIMIT 5")]
    recent_convs = [dict(r) for r in db.execute(
        "SELECT id, title, updated_at FROM conversations ORDER BY updated_at DESC, id DESC LIMIT 5")]
    recent_cols = [dict(r) for r in db.execute(
        "SELECT c.id, c.name, COALESCE(c.last_accessed_at, c.created_at) AS at, "
        "(SELECT COUNT(*) FROM collection_documents cd WHERE cd.collection_id=c.id) AS document_count "
        "FROM collections c ORDER BY at DESC LIMIT 5")]
    recent_research = [dict(r) for r in db.execute(
        "SELECT id, question, created_at FROM research_sessions ORDER BY id DESC LIMIT 5")]
    recent_searches = [dict(r) for r in db.execute(
        "SELECT query, result_count, created_at FROM searches ORDER BY id DESC LIMIT 5")]
    return jsonify(
        stats=stats, activity=activity, types=types, user_name=settings["user_name"], ai=_ai_state(settings),
        recent={"documents": recent_docs, "conversations": recent_convs, "collections": recent_cols,
                "research": recent_research, "searches": recent_searches},
    )


# --- settings ---------------------------------------------------------------------------

def _settings_payload(db) -> dict:
    s = svc.get_settings(db)
    cfg = current_app.config
    return {
        "settings": s,
        "ai": _ai_state(s),
        "limits": {"max_upload_mb": cfg["MAX_UPLOAD_MB"], "supported_types": sorted(e.lstrip(".") for e in SUPPORTED_EXTENSIONS)},
        "embedder": EMBEDDER_NAME,
        "creator": "Mohib Ullah",
        "options": {"accents": list(svc.ACCENTS), "text_sizes": list(svc.TEXT_SIZES)},
    }


@bp.get("/settings")
def get_settings():
    return jsonify(_settings_payload(get_db()))


@bp.put("/settings")
def update_settings():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return api_error("Send the settings as a JSON object.", 400)
    db = get_db()
    try:
        svc.save_settings(db, body)
    except svc.SettingsError as exc:
        return api_error(str(exc), 400, "invalid_setting")
    return jsonify(_settings_payload(db))


@bp.put("/settings/api-key")
def set_api_key():
    if key_locked():
        return api_error("The API key is managed by whoever set up this copy of MAEVON.", 403, "key_locked")
    try:
        key = svc.validate_key((request.get_json(silent=True) or {}).get("api_key", ""))
    except svc.SettingsError as exc:
        return api_error(str(exc), 400, "invalid_key")
    try:
        svc.write_env_value("GROQ_API_KEY", key)
    except OSError:
        log.exception("Could not write .env")
        return api_error("The key couldn't be saved to the .env file. Check folder permissions.", 500)
    os.environ["GROQ_API_KEY"] = key
    return jsonify(_settings_payload(get_db()))


@bp.delete("/settings/api-key")
def delete_api_key():
    if key_locked():
        return api_error("The API key is managed by whoever set up this copy of MAEVON.", 403, "key_locked")
    try:
        svc.write_env_value("GROQ_API_KEY", None)
    except OSError:
        log.exception("Could not update .env")
        return api_error("The .env file couldn't be updated.", 500)
    os.environ.pop("GROQ_API_KEY", None)
    return jsonify(_settings_payload(get_db()))


@bp.get("/settings/models")
def models():
    try:
        return jsonify(models=groq_client.list_models())
    except groq_client.GroqError as exc:
        return api_error(exc.user_message, 502 if exc.code != "missing_key" else 400, exc.code)


@bp.post("/settings/test-connection")
def test_connection():
    body = request.get_json(silent=True) or {}
    settings = svc.get_settings(get_db())
    model = str(body.get("model") or svc.effective_model(settings)).strip()
    try:
        return jsonify(ok=True, **groq_client.test_connection(model))
    except groq_client.GroqError as exc:
        return api_error(exc.user_message, 502 if exc.code != "missing_key" else 400, exc.code)


# --- sources ---------------------------------------------------------------------------

@bp.get("/sources")
def sources():
    db = get_db()
    q = request.args.get("q", "").strip().lower()
    doc_filter = request.args.get("document_id", type=int)
    origin = request.args.get("origin")
    existing = {r["id"] for r in db.execute("SELECT id FROM documents")}
    entries: list[dict] = []

    def add(src: dict, otype: str, oid: int, otitle: str, at: str):
        entries.append({
            "document_id": src.get("document_id"), "filename": src.get("filename"), "page": src.get("page"),
            "excerpt": (src.get("text") or "")[:600], "score": src.get("score"), "relevance": src.get("relevance"),
            "cited": bool(src.get("cited")), "ref": src.get("ref"),
            "document_exists": src.get("document_id") in existing,
            "origin": {"type": otype, "id": oid, "title": otitle}, "created_at": at,
        })

    if origin in (None, "", "conversation"):
        for m in db.execute(
            "SELECT m.id, m.sources, m.created_at, m.conversation_id, c.title FROM messages m "
            "JOIN conversations c ON c.id = m.conversation_id WHERE m.sources IS NOT NULL ORDER BY m.id DESC LIMIT 150"):
            for s in json.loads(m["sources"]):
                add(s, "conversation", m["conversation_id"], m["title"], m["created_at"])
    if origin in (None, "", "research"):
        for r in db.execute("SELECT id, question, result, created_at FROM research_sessions ORDER BY id DESC LIMIT 60"):
            for s in json.loads(r["result"]).get("evidence", []):
                add(s, "research", r["id"], r["question"], r["created_at"])
    if doc_filter:
        entries = [e for e in entries if e["document_id"] == doc_filter]
    if q:
        entries = [e for e in entries if q in (e["filename"] or "").lower() or q in e["excerpt"].lower()
                   or q in e["origin"]["title"].lower()]
    entries.sort(key=lambda e: e["created_at"], reverse=True)
    return jsonify(sources=entries[:300], total=len(entries))


@bp.get("/suggestions")
def suggestions():
    db = get_db()
    names = [r["filename"] for r in db.execute(
        "SELECT filename FROM documents WHERE status='ready' ORDER BY id DESC LIMIT 2")]
    if not names:
        return jsonify(suggestions=[], has_documents=False)
    out = [f"Summarize “{names[0]}”", "What are the key points across my documents?"]
    if len(names) > 1:
        out.append(f"How do “{names[0]}” and “{names[1]}” relate?")
    out.append("List any dates, deadlines or numbers mentioned in my documents")
    return jsonify(suggestions=out[:4], has_documents=True)
