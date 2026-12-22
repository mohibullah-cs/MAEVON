"""Knowledge Library: upload, list, inspect, re-index, delete."""
from __future__ import annotations

import hashlib
import logging
import uuid
import zipfile
from pathlib import Path

from flask import current_app, jsonify, request, send_from_directory

from ..config import SUPPORTED_EXTENSIONS
from ..db import get_db
from ..services.processing import start_processing
from ..services.settings import get_settings
from ..utils import api_error, clean_filename, extension_of, now_iso
from . import bp

log = logging.getLogger("maevon.documents")


def doc_dict(row, collections_by_doc: dict | None = None) -> dict:
    cols = (collections_by_doc or {}).get(row["id"], [])
    return {
        "id": row["id"],
        "filename": row["filename"],
        "file_type": row["file_type"],
        "size_bytes": row["size_bytes"],
        "status": row["status"],
        "error": row["error"],
        "chunk_count": row["chunk_count"],
        "page_count": row["page_count"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "collections": cols,
        "collection_ids": [c["id"] for c in cols],
    }


def _collections_map(db, doc_ids: list[int] | None = None) -> dict:
    sql = (
        "SELECT cd.document_id, c.id, c.name FROM collection_documents cd "
        "JOIN collections c ON c.id = cd.collection_id"
    )
    params: list = []
    if doc_ids is not None:
        if not doc_ids:
            return {}
        sql += f" WHERE cd.document_id IN ({','.join('?' * len(doc_ids))})"
        params = doc_ids
    out: dict = {}
    for r in db.execute(sql + " ORDER BY c.name", params):
        out.setdefault(r["document_id"], []).append({"id": r["id"], "name": r["name"]})
    return out


@bp.get("/documents")
def list_documents():
    db = get_db()
    sql = "SELECT d.* FROM documents d WHERE 1=1"
    params: list = []
    q = request.args.get("q", "").strip()
    if q:
        esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        sql += " AND d.filename LIKE ? ESCAPE '\\'"
        params.append(f"%{esc}%")
    if request.args.get("status") in ("processing", "ready", "failed"):
        sql += " AND d.status = ?"
        params.append(request.args["status"])
    if request.args.get("type") in ("pdf", "docx", "txt"):
        sql += " AND d.file_type = ?"
        params.append(request.args["type"])
    cid = request.args.get("collection_id", type=int)
    if cid:
        sql += " AND d.id IN (SELECT document_id FROM collection_documents WHERE collection_id = ?)"
        params.append(cid)
    sql += " ORDER BY d.created_at DESC, d.id DESC"
    rows = db.execute(sql, params).fetchall()
    cmap = _collections_map(db)
    docs = [doc_dict(r, cmap) for r in rows]
    return jsonify(documents=docs, count=len(docs), processing=sum(d["status"] == "processing" for d in docs))


def _check_signature(path: Path, ext: str) -> str | None:
    """Return an error message when the file content doesn't match its extension."""
    with path.open("rb") as fh:
        head = fh.read(8192)
    if ext == ".pdf":
        if b"%PDF-" not in head[:1024]:
            return "This file isn't a valid PDF."
    elif ext == ".docx":
        if not head.startswith(b"PK\x03\x04"):
            return "This file isn't a valid Word (.docx) document."
        try:
            with zipfile.ZipFile(path) as z:
                if "word/document.xml" not in z.namelist():
                    return "This file isn't a valid Word (.docx) document."
        except zipfile.BadZipFile:
            return "This Word document appears to be damaged."
    elif ext == ".txt":
        if b"\x00" in head and not head.startswith((b"\xff\xfe", b"\xfe\xff")):
            return "This doesn't look like a plain-text file."
    return None


def _ingest(fs, collection_id: int | None) -> dict:
    cfg = current_app.config
    name = clean_filename(fs.filename)
    ext = extension_of(name)
    if ext not in SUPPORTED_EXTENSIONS:
        return {"filename": name, "ok": False, "error": "Unsupported file type. Upload PDF, DOCX or TXT files."}
    stored = f"{uuid.uuid4().hex}{ext}"
    dest: Path = cfg["UPLOAD_DIR"] / stored
    if dest.resolve().parent != cfg["UPLOAD_DIR"].resolve():  # defence in depth
        return {"filename": name, "ok": False, "error": "Invalid file name."}
    sha = hashlib.sha256()
    size = 0
    limit = cfg["MAX_UPLOAD_BYTES"]
    try:
        with dest.open("wb") as out:
            while True:
                block = fs.stream.read(1024 * 1024)
                if not block:
                    break
                size += len(block)
                if size > limit:
                    raise OverflowError
                sha.update(block)
                out.write(block)
    except OverflowError:
        dest.unlink(missing_ok=True)
        return {"filename": name, "ok": False, "error": f"File is larger than the {cfg['MAX_UPLOAD_MB']} MB limit."}
    except OSError:
        log.exception("Could not write upload")
        dest.unlink(missing_ok=True)
        return {"filename": name, "ok": False, "error": "The file could not be saved on the server."}
    if size == 0:
        dest.unlink(missing_ok=True)
        return {"filename": name, "ok": False, "error": "This file is empty."}
    problem = _check_signature(dest, ext)
    if problem:
        dest.unlink(missing_ok=True)
        return {"filename": name, "ok": False, "error": problem}

    db = get_db()
    existing = db.execute("SELECT id, filename FROM documents WHERE sha256 = ?", (sha.hexdigest(),)).fetchone()
    if existing:
        dest.unlink(missing_ok=True)
        return {
            "filename": name, "ok": False, "duplicate": True, "document_id": existing["id"],
            "error": f"Already in your library as “{existing['filename']}”.",
        }
    ts = now_iso()
    cur = db.execute(
        "INSERT INTO documents(filename, stored_name, file_type, size_bytes, sha256, status, created_at, updated_at) "
        "VALUES (?,?,?,?,?,'processing',?,?)",
        (name, stored, SUPPORTED_EXTENSIONS[ext], size, sha.hexdigest(), ts, ts),
    )
    doc_id = cur.lastrowid
    if collection_id and db.execute("SELECT 1 FROM collections WHERE id=?", (collection_id,)).fetchone():
        db.execute(
            "INSERT OR IGNORE INTO collection_documents(collection_id, document_id, added_at) VALUES (?,?,?)",
            (collection_id, doc_id, ts),
        )
    db.commit()
    start_processing(cfg, doc_id)
    return {"filename": name, "ok": True, "document_id": doc_id}


@bp.post("/documents")
def upload_documents():
    files = [f for f in request.files.getlist("files") + request.files.getlist("file") if f and f.filename]
    if not files:
        return api_error("No file was received.", 400, "no_file")
    collection_id = request.form.get("collection_id", type=int)
    results = [_ingest(f, collection_id) for f in files[:20]]
    return jsonify(results=results), (200 if any(r["ok"] for r in results) else 400)


@bp.get("/documents/<int:doc_id>")
def get_document(doc_id: int):
    db = get_db()
    row = db.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
    if row is None:
        return api_error("Document not found.", 404, "not_found")
    data = doc_dict(row, _collections_map(db, [doc_id]))
    chunks = db.execute(
        "SELECT chunk_index, page, text FROM chunks WHERE document_id = ? ORDER BY chunk_index LIMIT 6", (doc_id,)
    ).fetchall()
    data["preview_chunks"] = [{"index": c["chunk_index"], "page": c["page"], "text": c["text"]} for c in chunks]
    return jsonify(document=data)


@bp.get("/documents/<int:doc_id>/file")
def download_document(doc_id: int):
    row = get_db().execute("SELECT filename, stored_name, file_type FROM documents WHERE id = ?", (doc_id,)).fetchone()
    if row is None:
        return api_error("Document not found.", 404, "not_found")
    upload_dir: Path = current_app.config["UPLOAD_DIR"]
    if not (upload_dir / row["stored_name"]).is_file():
        return api_error("The stored file is missing.", 404, "file_missing")
    mimetype = {"pdf": "application/pdf", "txt": "text/plain; charset=utf-8",
                "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}[row["file_type"]]
    return send_from_directory(
        upload_dir, row["stored_name"], mimetype=mimetype.split(";")[0],
        as_attachment=row["file_type"] == "docx", download_name=row["filename"],
    )


@bp.delete("/documents/<int:doc_id>")
def delete_document(doc_id: int):
    db = get_db()
    row = db.execute("SELECT stored_name FROM documents WHERE id = ?", (doc_id,)).fetchone()
    if row is None:
        return api_error("Document not found.", 404, "not_found")
    # chunks + collection links are removed by ON DELETE CASCADE in the same transaction
    db.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
    db.commit()
    path = current_app.config["UPLOAD_DIR"] / row["stored_name"]
    try:
        if path.resolve().parent == current_app.config["UPLOAD_DIR"].resolve():
            path.unlink(missing_ok=True)
    except OSError:
        log.warning("Could not remove stored file for document %s", doc_id, exc_info=True)
    return jsonify(ok=True)


@bp.post("/documents/<int:doc_id>/reindex")
def reindex_document(doc_id: int):
    db = get_db()
    if db.execute("SELECT 1 FROM documents WHERE id = ?", (doc_id,)).fetchone() is None:
        return api_error("Document not found.", 404, "not_found")
    db.execute("UPDATE documents SET status='processing', error=NULL, updated_at=? WHERE id=?", (now_iso(), doc_id))
    db.commit()
    start_processing(current_app.config, doc_id)
    return jsonify(ok=True)


@bp.post("/documents/reindex-all")
def reindex_all():
    db = get_db()
    ids = [r["id"] for r in db.execute("SELECT id FROM documents")]
    db.execute("UPDATE documents SET status='processing', error=NULL, updated_at=?", (now_iso(),))
    db.commit()
    for i in ids:
        start_processing(current_app.config, i)
    return jsonify(ok=True, count=len(ids))


@bp.put("/documents/<int:doc_id>/collections")
def set_document_collections(doc_id: int):
    db = get_db()
    if db.execute("SELECT 1 FROM documents WHERE id = ?", (doc_id,)).fetchone() is None:
        return api_error("Document not found.", 404, "not_found")
    body = request.get_json(silent=True) or {}
    ids = body.get("collection_ids")
    if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
        return api_error("collection_ids must be a list of numbers.", 400)
    valid = {r["id"] for r in db.execute("SELECT id FROM collections")}
    wanted = {i for i in ids if i in valid}
    db.execute("DELETE FROM collection_documents WHERE document_id = ?", (doc_id,))
    ts = now_iso()
    db.executemany(
        "INSERT INTO collection_documents(collection_id, document_id, added_at) VALUES (?,?,?)",
        [(c, doc_id, ts) for c in wanted],
    )
    db.commit()
    return jsonify(ok=True, collection_ids=sorted(wanted))
