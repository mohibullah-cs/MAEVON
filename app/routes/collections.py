"""Collections: persistent groups of documents."""
from __future__ import annotations

import sqlite3

from flask import jsonify, request

from ..db import get_db
from ..utils import api_error, now_iso
from . import bp
from .documents import _collections_map, doc_dict


def _name_from(body: dict):
    name = " ".join(str(body.get("name", "")).split())
    if not name:
        return None, "Give the collection a name."
    if len(name) > 60:
        return None, "Collection names can be up to 60 characters."
    return name, None


def _row(r) -> dict:
    return {
        "id": r["id"], "name": r["name"], "description": r["description"],
        "document_count": r["document_count"], "created_at": r["created_at"],
        "updated_at": r["updated_at"], "last_accessed_at": r["last_accessed_at"],
    }


_SELECT = (
    "SELECT c.*, (SELECT COUNT(*) FROM collection_documents cd WHERE cd.collection_id = c.id) AS document_count "
    "FROM collections c"
)


@bp.get("/collections")
def list_collections():
    rows = get_db().execute(_SELECT + " ORDER BY c.name COLLATE NOCASE").fetchall()
    return jsonify(collections=[_row(r) for r in rows])


@bp.post("/collections")
def create_collection():
    body = request.get_json(silent=True) or {}
    name, err = _name_from(body)
    if err:
        return api_error(err, 400)
    desc = str(body.get("description", "")).strip()[:300]
    db = get_db()
    ts = now_iso()
    try:
        cur = db.execute(
            "INSERT INTO collections(name, description, created_at, updated_at) VALUES (?,?,?,?)",
            (name, desc, ts, ts),
        )
        db.commit()
    except sqlite3.IntegrityError:
        return api_error("A collection with that name already exists.", 409, "duplicate")
    row = db.execute(_SELECT + " WHERE c.id = ?", (cur.lastrowid,)).fetchone()
    return jsonify(collection=_row(row)), 201


@bp.get("/collections/<int:cid>")
def get_collection(cid: int):
    db = get_db()
    row = db.execute(_SELECT + " WHERE c.id = ?", (cid,)).fetchone()
    if row is None:
        return api_error("Collection not found.", 404, "not_found")
    db.execute("UPDATE collections SET last_accessed_at = ? WHERE id = ?", (now_iso(), cid))
    db.commit()
    docs = db.execute(
        "SELECT d.* FROM documents d JOIN collection_documents cd ON cd.document_id = d.id "
        "WHERE cd.collection_id = ? ORDER BY cd.added_at DESC", (cid,)
    ).fetchall()
    cmap = _collections_map(db)
    return jsonify(collection=_row(row), documents=[doc_dict(d, cmap) for d in docs])


@bp.put("/collections/<int:cid>")
def update_collection(cid: int):
    body = request.get_json(silent=True) or {}
    db = get_db()
    if db.execute("SELECT 1 FROM collections WHERE id = ?", (cid,)).fetchone() is None:
        return api_error("Collection not found.", 404, "not_found")
    name, err = _name_from(body)
    if err:
        return api_error(err, 400)
    try:
        db.execute(
            "UPDATE collections SET name = ?, description = COALESCE(?, description), updated_at = ? WHERE id = ?",
            (name, str(body["description"]).strip()[:300] if "description" in body else None, now_iso(), cid),
        )
        db.commit()
    except sqlite3.IntegrityError:
        return api_error("A collection with that name already exists.", 409, "duplicate")
    return jsonify(collection=_row(db.execute(_SELECT + " WHERE c.id = ?", (cid,)).fetchone()))


@bp.delete("/collections/<int:cid>")
def delete_collection(cid: int):
    db = get_db()
    if db.execute("SELECT 1 FROM collections WHERE id = ?", (cid,)).fetchone() is None:
        return api_error("Collection not found.", 404, "not_found")
    db.execute("DELETE FROM collections WHERE id = ?", (cid,))  # documents themselves are kept
    db.commit()
    return jsonify(ok=True)


@bp.post("/collections/<int:cid>/documents")
def add_documents(cid: int):
    db = get_db()
    if db.execute("SELECT 1 FROM collections WHERE id = ?", (cid,)).fetchone() is None:
        return api_error("Collection not found.", 404, "not_found")
    ids = (request.get_json(silent=True) or {}).get("document_ids")
    if not isinstance(ids, list) or not ids or not all(isinstance(i, int) for i in ids):
        return api_error("Choose at least one document.", 400)
    valid = {r["id"] for r in db.execute(f"SELECT id FROM documents WHERE id IN ({','.join('?' * len(ids))})", ids)}
    ts = now_iso()
    for i in valid:
        db.execute(
            "INSERT OR IGNORE INTO collection_documents(collection_id, document_id, added_at) VALUES (?,?,?)",
            (cid, i, ts),
        )
    db.execute("UPDATE collections SET updated_at = ? WHERE id = ?", (ts, cid))
    db.commit()
    return jsonify(ok=True, added=len(valid))


@bp.delete("/collections/<int:cid>/documents/<int:doc_id>")
def remove_document(cid: int, doc_id: int):
    db = get_db()
    cur = db.execute("DELETE FROM collection_documents WHERE collection_id=? AND document_id=?", (cid, doc_id))
    db.commit()
    if cur.rowcount == 0:
        return api_error("That document isn't in this collection.", 404, "not_found")
    return jsonify(ok=True)
