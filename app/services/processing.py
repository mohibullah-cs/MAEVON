"""Document ingestion pipeline: extract -> clean -> chunk -> embed -> store."""
from __future__ import annotations

import logging
import threading
from pathlib import Path

from ..db import connect
from ..utils import now_iso
from .chunking import chunk_segments
from .embeddings import EMBEDDER
from .extraction import ExtractionError, extract_text
from .settings import get_settings

log = logging.getLogger("maevon.processing")


def process_document(db_path: Path, upload_dir: Path, doc_id: int) -> None:
    conn = connect(db_path)
    try:
        doc = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
        if doc is None:
            return
        settings = get_settings(conn)
        path = upload_dir / doc["stored_name"]
        conn.execute("DELETE FROM chunks WHERE document_id = ?", (doc_id,))
        conn.execute(
            "UPDATE documents SET status='processing', error=NULL, chunk_count=0, updated_at=? WHERE id=?",
            (now_iso(), doc_id),
        )
        conn.commit()
        try:
            if not path.is_file():
                raise ExtractionError("The stored file is missing. Please upload it again.")
            segments = extract_text(path, doc["file_type"])
            chunks = chunk_segments(segments, settings["chunk_size"], settings["chunk_overlap"])
            if not chunks:
                raise ExtractionError("No readable text was found in this file.")
            vectors = EMBEDDER.embed_many([c.text for c in chunks])
            pages = {s.page for s in segments if s.page}
            conn.execute("BEGIN")
            conn.executemany(
                "INSERT INTO chunks(document_id, chunk_index, page, text, char_count, embedding) "
                "VALUES (?,?,?,?,?,?)",
                [
                    (doc_id, c.index, c.page, c.text, len(c.text), EMBEDDER.to_bytes(v))
                    for c, v in zip(chunks, vectors)
                ],
            )
            conn.execute(
                "UPDATE documents SET status='ready', error=NULL, chunk_count=?, page_count=?, updated_at=? "
                "WHERE id=?",
                (len(chunks), max(pages) if pages else None, now_iso(), doc_id),
            )
            conn.commit()
            log.info("Document %s processed into %d chunks", doc_id, len(chunks))
        except ExtractionError as exc:
            conn.rollback()
            _fail(conn, doc_id, str(exc))
        except Exception:
            conn.rollback()
            log.exception("Unexpected failure while processing document %s", doc_id)
            _fail(conn, doc_id, "Processing failed unexpectedly. Try re-indexing; see the server log for details.")
    finally:
        conn.close()


def _fail(conn, doc_id: int, message: str) -> None:
    conn.execute("DELETE FROM chunks WHERE document_id = ?", (doc_id,))
    conn.execute(
        "UPDATE documents SET status='failed', error=?, chunk_count=0, updated_at=? WHERE id=?",
        (message, now_iso(), doc_id),
    )
    conn.commit()


def start_processing(app_config, doc_id: int) -> None:
    args = (app_config["DB_PATH"], app_config["UPLOAD_DIR"], doc_id)
    if app_config.get("SYNC_PROCESSING"):
        process_document(*args)
    else:
        threading.Thread(target=process_document, args=args, daemon=True, name=f"ingest-{doc_id}").start()


def recover_interrupted(db_path: Path) -> int:
    """Documents left in 'processing' by a crash/restart are marked failed (never silently 'ready')."""
    conn = connect(db_path)
    try:
        cur = conn.execute(
            "UPDATE documents SET status='failed', error=?, updated_at=? WHERE status='processing'",
            ("Processing was interrupted by a restart. Use Re-index to try again.", now_iso()),
        )
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()
