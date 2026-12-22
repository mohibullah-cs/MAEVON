"""Retrieval-Augmented Generation: query handling, retrieval, prompt construction, citations."""
from __future__ import annotations

import json
import logging
import re

from . import groq_client, vectorstore

log = logging.getLogger("maevon.rag")

GREETING = re.compile(
    r"^\s*(hi|hello|hey|yo|thanks|thank you|good (morning|afternoon|evening)|who are you|what can you do|help)\b[\s!.?]*$",
    re.I,
)
DOC_INTENT = re.compile(
    r"\b(my|our|the|this|that|these|those|uploaded|attached)\s+(\w+\s+)?"
    r"(documents?|docs?|files?|pdfs?|papers?|reports?|notes|library|collection|sources?|knowledge base|contract|article)\b"
    r"|\baccording to\b|\bin (the|my) (document|file|pdf|text|paper|report)\b"
    r"|\bwhat does (it|the \w+) say\b|\bsummari[sz]e (it|this|that|the)\b",
    re.I,
)

SYSTEM_GROUNDED = (
    "You are MAEVON, a personal knowledge assistant. Answer the user's question using ONLY the numbered "
    "context passages below; they come from the user's own documents.\n"
    "Rules:\n"
    "- Support every claim with the passage number in square brackets, e.g. [S1] or [S1][S3].\n"
    "- If the passages do not contain enough information, say so plainly and state what is missing. "
    "Do not guess or fill gaps with outside knowledge.\n"
    "- Never cite a passage number that is not listed. Never invent page numbers, quotations or file names.\n"
    "- Be concise and well organised: short paragraphs or bullet points."
)
SYSTEM_GENERAL = (
    "You are MAEVON, a personal knowledge assistant. For this message no passages from the user's documents "
    "were used, so answer from general knowledge, concisely and honestly. Do not claim to have read any of the "
    "user's documents or cite sources. If the user is really asking about their own documents, say you found "
    "nothing relevant in their library."
)

NO_SUPPORT_TEXT = (
    "I searched your documents but couldn't find anything relevant to that question, so I won't guess. "
    "Try rephrasing it, check that the right document is uploaded and finished processing, or lower the "
    "similarity threshold in Settings → Knowledge."
)
EMPTY_LIBRARY_TEXT = (
    "Your knowledge library is empty, so there is nothing to search yet. Upload a PDF, DOCX or TXT file in the "
    "Knowledge Library and I'll be able to answer questions about it."
)


def expand_query(query: str, model: str) -> str:
    """Ask the LLM for synonyms/related keywords so retrieval can bridge different wording."""
    if not groq_client.is_configured():
        return ""
    try:
        text = groq_client.chat_completion(
            [
                {
                    "role": "system",
                    "content": "You help a document search engine. Reply with ONE line: up to 10 synonyms or "
                    "closely related keywords for the user's query, comma-separated. No explanation.",
                },
                {"role": "user", "content": query[:500]},
            ],
            model=model,
            temperature=0,
            max_tokens=60,
            timeout=12,
        )
    except groq_client.GroqError as exc:
        log.info("Query expansion skipped: %s", exc.code)
        return ""
    except Exception:
        log.warning("Query expansion failed", exc_info=True)
        return ""
    line = text.strip().splitlines()[0] if text.strip() else ""
    return re.sub(r"[^\w\s,\-]", "", line)[:200]


def retrieve(conn, query: str, settings: dict, *, model: str, collection_id=None, document_ids=None,
             file_types=None, top_k=None, expand: bool | None = None) -> tuple[list[dict], str]:
    expansion = ""
    if (settings.get("expand_queries") if expand is None else expand) and len(query) > 3:
        expansion = expand_query(query, model)
    hits = vectorstore.search(
        conn,
        query,
        extra_terms=expansion,
        top_k=top_k or settings["top_k"],
        threshold=settings["similarity_threshold"],
        document_ids=document_ids,
        collection_id=collection_id,
        file_types=file_types,
        max_per_document=max(3, (top_k or settings["top_k"]) // 2 + 1),
    )
    return hits, expansion


def library_has_documents(conn, collection_id=None) -> bool:
    if collection_id:
        row = conn.execute(
            "SELECT 1 FROM collection_documents cd JOIN documents d ON d.id=cd.document_id "
            "WHERE cd.collection_id=? AND d.status='ready' LIMIT 1", (collection_id,)).fetchone()
    else:
        row = conn.execute("SELECT 1 FROM documents WHERE status='ready' LIMIT 1").fetchone()
    return row is not None


def decide_mode(question: str, hits: list[dict], has_docs: bool) -> str:
    """grounded | general | no_support | empty_library"""
    if hits:
        return "grounded"
    if DOC_INTENT.search(question):
        return "no_support" if has_docs else "empty_library"
    return "general"


def source_payload(hits: list[dict]) -> list[dict]:
    out = []
    for i, h in enumerate(hits, start=1):
        out.append(
            {
                "ref": i,
                "document_id": h["document_id"],
                "filename": h["filename"],
                "page": h["page"],
                "chunk_index": h["chunk_index"],
                "score": h["score"],
                "relevance": h["relevance"],
                "text": h["text"],
                "cited": False,
            }
        )
    return out


def build_messages(question: str, history: list[dict], hits: list[dict], mode: str) -> list[dict]:
    if mode == "grounded":
        blocks = []
        for i, h in enumerate(hits, start=1):
            where = f"File: {h['filename']}" + (f" · Page {h['page']}" if h["page"] else "")
            blocks.append(f"[S{i}] {where}\n{h['text']}")
        system = SYSTEM_GROUNDED + "\n\nContext passages:\n\n" + "\n\n".join(blocks)
    else:
        system = SYSTEM_GENERAL
    messages = [{"role": "system", "content": system}]
    for m in history[-8:]:
        messages.append({"role": m["role"], "content": m["content"][:3000]})
    messages.append({"role": "user", "content": question})
    return messages


_CITE = re.compile(r"\[S(\d+)\]")


def finalize_citations(answer: str, sources: list[dict]) -> tuple[str, list[dict]]:
    """Mark which retrieved sources were really cited; strip markers that point nowhere."""
    valid = {s["ref"] for s in sources}
    cited = {int(n) for n in _CITE.findall(answer) if int(n) in valid}
    cleaned = _CITE.sub(lambda m: m.group(0) if int(m.group(1)) in valid else "", answer)
    for s in sources:
        s["cited"] = s["ref"] in cited
    return cleaned, sources


# --- Research --------------------------------------------------------------------------

RESEARCH_SYSTEM = (
    "You are a careful research analyst. Using ONLY the numbered evidence passages provided, answer the research "
    "question. Respond with a single JSON object with exactly these keys:\n"
    '{"summary": string (3-6 sentences, cite passages like [S1]),\n'
    ' "key_findings": [{"finding": string, "sources": [passage numbers]}],\n'
    ' "quotations": [{"quote": string copied VERBATIM from a passage, "source": passage number}],\n'
    ' "limitations": string (what the evidence does not cover),\n'
    ' "follow_up_questions": [string]}\n'
    "Never invent facts, quotations, passage numbers or page numbers. If the evidence is insufficient, say so in "
    "'summary' and leave the lists empty."
)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def build_research_messages(question: str, hits: list[dict]) -> list[dict]:
    blocks = []
    for i, h in enumerate(hits, start=1):
        where = f"File: {h['filename']}" + (f" · Page {h['page']}" if h["page"] else "")
        blocks.append(f"[S{i}] {where}\n{h['text']}")
    return [
        {"role": "system", "content": RESEARCH_SYSTEM},
        {"role": "user", "content": f"Research question: {question}\n\nEvidence passages:\n\n" + "\n\n".join(blocks)},
    ]


def parse_research(raw: str, sources: list[dict]) -> dict:
    """Parse model JSON and drop anything that cannot be verified against the retrieved evidence."""
    text = raw.strip()
    try:
        data = json.loads(text)
    except ValueError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise ValueError("no json")
        data = json.loads(m.group(0))
    if not isinstance(data, dict):
        raise ValueError("not an object")
    valid = {s["ref"]: s for s in sources}
    dropped = 0

    def refs(values):
        out = []
        for v in values if isinstance(values, list) else []:
            try:
                n = int(re.sub(r"\D", "", str(v)) or 0)
            except ValueError:
                continue
            if n in valid and n not in out:
                out.append(n)
        return out

    findings = []
    for f in data.get("key_findings") or []:
        if isinstance(f, dict) and str(f.get("finding", "")).strip():
            r = refs(f.get("sources"))
            if not r:
                dropped += 1
                continue
            findings.append({"finding": str(f["finding"]).strip(), "sources": r})

    quotes = []
    for q in data.get("quotations") or []:
        if not isinstance(q, dict):
            continue
        try:
            n = int(re.sub(r"\D", "", str(q.get("source", ""))) or 0)
        except ValueError:
            n = 0
        quote = str(q.get("quote", "")).strip().strip('"“”')
        if n in valid and len(quote) >= 12 and _norm(quote) in _norm(valid[n]["text"]):
            quotes.append({"quote": quote, "source": n})
        else:
            dropped += 1

    summary = str(data.get("summary", "")).strip()
    # Summary citations are evidence usage too. finalize_citations marks the
    # exact source records and removes references that were never retrieved.
    summary, _ = finalize_citations(summary, sources)
    for f in findings:
        for n in f["sources"]:
            valid[n]["cited"] = True
    for q in quotes:
        valid[q["source"]]["cited"] = True
    follow = [str(x).strip() for x in (data.get("follow_up_questions") or []) if str(x).strip()][:5]
    return {
        "summary": summary,
        "key_findings": findings,
        "quotations": quotes,
        "limitations": str(data.get("limitations", "")).strip(),
        "follow_up_questions": follow,
        "unverified_items_removed": dropped,
    }