"""Persistent vector store backed by SQLite (embeddings are float32 BLOBs in `chunks`).

Why not Chroma/FAISS? A personal library is thousands of chunks, not millions: brute-force
cosine similarity with NumPy is instant at that scale, has zero native-build risk on new
Python versions, supports document / collection / file-type filtering with plain SQL, and
document deletion is a single transactional `DELETE ... ON DELETE CASCADE`.

Scoring
-------
Candidates are first ranked by cosine similarity of their stored embeddings. The best
candidates are then re-ranked with a hybrid score
    score = 0.6 * cosine + 0.4 * query-term coverage
where coverage is the (length-weighted) share of the query's meaningful terms that appear in
the chunk. This stops long chunks that merely share one common word from beating short,
focused ones, and rejects chunks that share nothing informative with the query.
"""
from __future__ import annotations

import numpy as np

from .embeddings import EMBEDDER, tokenize

CANDIDATES = 80


def relevance_label(score: float) -> str:
    if score >= 0.42:
        return "high"
    if score >= 0.27:
        return "medium"
    return "low"


def _weight(token: str) -> float:
    return 0.4 + 0.6 * min(len(token), 9) / 9


def _coverage(query_tokens: list[str], extra_tokens: set[str], chunk_tokens: set[str]) -> tuple[float, bool]:
    """Returns (coverage 0..1, matched_an_informative_term)."""
    total = sum(_weight(t) for t in query_tokens) or 1.0
    matched = [t for t in query_tokens if t in chunk_tokens]
    got = sum(_weight(t) for t in matched)
    got += sum(_weight(t) for t in extra_tokens if t in chunk_tokens) * 0.5  # synonyms help, never hurt
    informative = any(len(t) >= 5 for t in matched) or any(len(t) >= 5 and t in chunk_tokens for t in extra_tokens)
    return min(1.0, got / total), informative


def search(
    conn,
    query: str,
    top_k: int = 6,
    threshold: float = 0.18,
    document_ids: list[int] | None = None,
    collection_id: int | None = None,
    file_types: list[str] | None = None,
    max_per_document: int | None = None,
    extra_terms: str = "",
) -> list[dict]:
    qvec = EMBEDDER.embed(query + (" " + extra_terms if extra_terms else ""))
    if not np.any(qvec):
        return []
    sql = (
        "SELECT c.id, c.embedding FROM chunks c JOIN documents d ON d.id = c.document_id "
        "WHERE d.status = 'ready'"
    )
    params: list = []
    if collection_id:
        sql += " AND c.document_id IN (SELECT document_id FROM collection_documents WHERE collection_id = ?)"
        params.append(collection_id)
    if document_ids:
        sql += f" AND c.document_id IN ({','.join('?' * len(document_ids))})"
        params.extend(document_ids)
    if file_types:
        sql += f" AND d.file_type IN ({','.join('?' * len(file_types))})"
        params.extend(file_types)
    rows = conn.execute(sql, params).fetchall()
    if not rows:
        return []
    matrix = np.vstack([np.frombuffer(r["embedding"], dtype=np.float32) for r in rows])
    cosines = matrix @ qvec
    order = np.argsort(-cosines)[:CANDIDATES]
    cand = {rows[int(i)]["id"]: float(cosines[i]) for i in order}

    detail = {
        r["id"]: r
        for r in conn.execute(
            "SELECT c.id, c.document_id, c.chunk_index, c.page, c.text, d.filename, d.file_type "
            f"FROM chunks c JOIN documents d ON d.id = c.document_id WHERE c.id IN ({','.join('?' * len(cand))})",
            list(cand),
        )
    }
    q_tokens = list(dict.fromkeys(tokenize(query)))
    extra = set(tokenize(extra_terms)) - set(q_tokens)
    scored: list[tuple[float, dict, float]] = []
    for chunk_id, cos in cand.items():
        r = detail.get(chunk_id)
        if r is None:
            continue
        cov, informative = _coverage(q_tokens, extra, set(tokenize(r["text"])))
        if not informative and cov < 0.5 and cos < 0.3:
            continue
        score = 0.6 * cos + 0.4 * cov
        if score >= threshold:
            scored.append((score, r, cos))
    scored.sort(key=lambda t: -t[0])

    hits: list[dict] = []
    per_doc: dict[int, int] = {}
    for score, r, cos in scored:
        if max_per_document and per_doc.get(r["document_id"], 0) >= max_per_document:
            continue
        per_doc[r["document_id"]] = per_doc.get(r["document_id"], 0) + 1
        hits.append(
            {
                "chunk_id": r["id"],
                "document_id": r["document_id"],
                "filename": r["filename"],
                "file_type": r["file_type"],
                "page": r["page"],
                "chunk_index": r["chunk_index"],
                "score": round(score, 4),
                "relevance": relevance_label(score),
                "text": r["text"],
            }
        )
        if len(hits) >= top_k:
            break
    return hits


def delete_document_vectors(conn, document_id: int) -> int:
    cur = conn.execute("DELETE FROM chunks WHERE document_id = ?", (document_id,))
    return cur.rowcount
