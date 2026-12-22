"""Semantic search across documents and collections."""
from __future__ import annotations

import logging
import time

from flask import jsonify, request

from ..db import get_db
from ..services import rag
from ..services.settings import effective_model, get_settings
from ..utils import api_error, now_iso
from . import bp

log = logging.getLogger("maevon.search")


@bp.post("/search")
def semantic_search():
    body = request.get_json(silent=True) or {}
    query = " ".join(str(body.get("query", "")).split())
    if not query:
        return api_error("Type something to search for.", 400)
    if len(query) > 500:
        return api_error("Search queries can be up to 500 characters.", 400)
    db = get_db()
    settings = get_settings(db)
    cid = body.get("collection_id") if isinstance(body.get("collection_id"), int) else None
    doc_id = body.get("document_id") if isinstance(body.get("document_id"), int) else None
    types = [t for t in (body.get("file_types") or []) if t in ("pdf", "docx", "txt")] or None
    try:
        threshold = float(body.get("min_score", settings["similarity_threshold"]))
    except (TypeError, ValueError):
        threshold = settings["similarity_threshold"]
    threshold = min(max(threshold, 0.0), 0.9)
    limit = body.get("limit") if isinstance(body.get("limit"), int) else 12
    limit = min(max(limit, 1), 30)
    started = time.time()
    try:
        s = dict(settings, similarity_threshold=threshold)
        hits, expansion = rag.retrieve(
            db, query, s, model=effective_model(settings), collection_id=cid,
            document_ids=[doc_id] if doc_id else None, file_types=types, top_k=limit,
            expand=bool(body.get("expand", settings["expand_queries"])),
        )
    except Exception:
        log.exception("Search failed")
        return api_error("Search failed. Please try again.", 500, "search_failed")
    db.execute("INSERT INTO searches(query, result_count, created_at) VALUES (?,?,?)", (query, len(hits), now_iso()))
    if cid:
        db.execute("UPDATE collections SET last_accessed_at = ? WHERE id = ?", (now_iso(), cid))
    db.commit()
    return jsonify(
        query=query, expanded_terms=expansion, count=len(hits), results=hits,
        took_ms=int((time.time() - started) * 1000),
        library_empty=not rag.library_has_documents(db, cid),
    )


@bp.get("/search/recent")
def recent_searches():
    rows = get_db().execute(
        "SELECT query, MAX(created_at) AS at FROM searches GROUP BY query ORDER BY at DESC LIMIT 8"
    ).fetchall()
    return jsonify(searches=[{"query": r["query"], "created_at": r["at"]} for r in rows])
