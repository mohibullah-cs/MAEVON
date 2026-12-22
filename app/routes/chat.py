
"""Conversations and the streaming AI assistant."""
from __future__ import annotations

import json
import logging
import re

from flask import Response, current_app, jsonify, request

from ..db import connect, get_db
from ..services import groq_client, rag
from ..services.settings import effective_model, get_settings
from ..utils import api_error, make_title, now_iso
from . import bp

log = logging.getLogger("maevon.chat")
MAX_MESSAGE = 8000


def _conv(r) -> dict:
    return {
        "id": r["id"],
        "title": r["title"],
        "created_at": r["created_at"],
        "updated_at": r["updated_at"],
        "message_count": (
            r["message_count"] if "message_count" in r.keys() else None
        ),
    }


def _is_creator_question(question: str) -> bool:
    q = re.sub(r"[^\w\s']", " ", question.lower())
    q = " ".join(q.split())

    patterns = [
        r"\bwho\s+(created|made|built|developed)\s+(you|maevon)\b",
        r"\bwho\s+is\s+(your|maevon's)\s+(creator|founder|developer)\b",
        r"\bwho\s+(is|was)\s+your\s+creator\b",
        r"\bwho\s+(created|made|built|developed)\s+this\s+(assistant|ai)\b",
        r"\bcreator\s+of\s+(you|maevon)\b",
        r"\bwho\s+founded\s+maevon\b",
        r"\bwho\s+is\s+behind\s+maevon\b",
        r"\bwho\s+owns\s+maevon\b",
        r"\bwho\s+is\s+your\s+developer\b",
        r"\bwho\s+developed\s+you\b",
    ]

    return any(re.search(pattern, q) for pattern in patterns)


_LIST = (
    "SELECT c.*, "
    "(SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id) "
    "AS message_count "
    "FROM conversations c"
)


@bp.get("/conversations")
def list_conversations():
    q = request.args.get("q", "").strip()
    sql, params = _LIST, []

    if q:
        esc = (
            q.replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )
        sql += (
            " WHERE c.title LIKE ? ESCAPE '\\' OR c.id IN "
            "(SELECT conversation_id FROM messages "
            "WHERE content LIKE ? ESCAPE '\\')"
        )
        params = [f"%{esc}%", f"%{esc}%"]

    rows = get_db().execute(
        sql + " ORDER BY c.updated_at DESC, c.id DESC LIMIT 200",
        params,
    ).fetchall()

    return jsonify(conversations=[_conv(r) for r in rows])


@bp.post("/conversations")
def create_conversation():
    db = get_db()
    ts = now_iso()

    cur = db.execute(
        "INSERT INTO conversations "
        "(title, title_auto, created_at, updated_at) "
        "VALUES ('New conversation', 1, ?, ?)",
        (ts, ts),
    )
    db.commit()

    row = db.execute(
        _LIST + " WHERE c.id=?",
        (cur.lastrowid,),
    ).fetchone()

    return jsonify(conversation=_conv(row)), 201


@bp.get("/conversations/<int:cid>")
def get_conversation(cid: int):
    db = get_db()

    row = db.execute(
        _LIST + " WHERE c.id = ?",
        (cid,),
    ).fetchone()

    if row is None:
        return api_error("Conversation not found.", 404, "not_found")

    msgs = db.execute(
        "SELECT * FROM messages WHERE conversation_id = ? ORDER BY id",
        (cid,),
    ).fetchall()

    return jsonify(
        conversation=_conv(row),
        messages=[
            {
                "id": m["id"],
                "role": m["role"],
                "content": m["content"],
                "mode": m["mode"],
                "sources": json.loads(m["sources"]) if m["sources"] else [],
                "created_at": m["created_at"],
            }
            for m in msgs
        ],
    )


@bp.put("/conversations/<int:cid>")
def rename_conversation(cid: int):
    title = " ".join(
        str((request.get_json(silent=True) or {}).get("title", "")).split()
    )

    if not title or len(title) > 120:
        return api_error(
            "Titles must be between 1 and 120 characters.",
            400,
        )

    db = get_db()

    cur = db.execute(
        "UPDATE conversations SET title=?, title_auto=0 WHERE id=?",
        (title, cid),
    )
    db.commit()

    if cur.rowcount == 0:
        return api_error("Conversation not found.", 404, "not_found")

    return jsonify(ok=True, title=title)


@bp.delete("/conversations/<int:cid>")
def delete_conversation(cid: int):
    db = get_db()

    cur = db.execute(
        "DELETE FROM conversations WHERE id = ?",
        (cid,),
    )
    db.commit()

    if cur.rowcount == 0:
        return api_error("Conversation not found.", 404, "not_found")

    return jsonify(ok=True)


@bp.delete("/conversations/<int:cid>/messages")
def clear_conversation(cid: int):
    db = get_db()

    if db.execute(
        "SELECT 1 FROM conversations WHERE id=?",
        (cid,),
    ).fetchone() is None:
        return api_error("Conversation not found.", 404, "not_found")

    db.execute(
        "DELETE FROM messages WHERE conversation_id = ?",
        (cid,),
    )

    db.execute(
        "UPDATE conversations SET updated_at=? WHERE id=?",
        (now_iso(), cid),
    )

    db.commit()

    return jsonify(ok=True)


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


def _format_research(result: dict) -> str:
    """Convert verified research JSON into readable Markdown."""
    parts = []

    summary = str(result.get("summary", "")).strip()
    if summary:
        parts.append("## Research summary\n\n" + summary)

    findings = result.get("key_findings") or []
    if findings:
        lines = ["## Key findings"]
        for item in findings:
            finding = str(item.get("finding", "")).strip()
            refs = item.get("sources") or []
            citations = " ".join(f"[S{n}]" for n in refs)
            if finding:
                lines.append(
                    f"- {finding}" + (f" {citations}" if citations else "")
                )
        if len(lines) > 1:
            parts.append("\n".join(lines))

    quotations = result.get("quotations") or []
    if quotations:
        lines = ["## Relevant quotations"]
        for item in quotations:
            quote = str(item.get("quote", "")).strip()
            source = item.get("source")
            if quote:
                lines.append(f'> "{quote}" [S{source}]')
        if len(lines) > 1:
            parts.append("\n".join(lines))

    limitations = str(result.get("limitations", "")).strip()
    if limitations:
        parts.append("## Limitations\n\n" + limitations)

    questions = result.get("follow_up_questions") or []
    if questions:
        lines = ["## Follow-up questions"]
        lines.extend(f"- {q}" for q in questions if str(q).strip())
        if len(lines) > 1:
            parts.append("\n".join(lines))

    return "\n\n".join(parts).strip()


@bp.post("/chat/stream")
def chat_stream():
    body = request.get_json(silent=True) or {}
    question = str(body.get("message", "")).strip()

    if not question:
        return api_error("Type a message first.", 400)

    if len(question) > MAX_MESSAGE:
        return api_error(
            f"Messages can be up to {MAX_MESSAGE} characters.",
            400,
        )

    creator_question = _is_creator_question(question)

    requested_mode = str(
        body.get("mode", "general")
    ).strip().lower()

    if creator_question:
        requested_mode = "general"

    if requested_mode not in ("general", "knowledge", "research"):
        return api_error("Invalid assistant mode.", 400)

    conv_id = (
        body.get("conversation_id")
        if isinstance(body.get("conversation_id"), int)
        else None
    )

    collection_id = (
        body.get("collection_id")
        if isinstance(body.get("collection_id"), int)
        else None
    )

    if requested_mode == "general":
        collection_id = None

    db_path = current_app.config["DB_PATH"]
    probe = get_db()

    if conv_id and probe.execute(
        "SELECT 1 FROM conversations WHERE id=?",
        (conv_id,),
    ).fetchone() is None:
        return api_error(
            "Conversation not found.",
            404,
            "not_found",
        )

    def generate():
        db = connect(db_path)
        assistant_text: list[str] = []
        saved = False
        sources: list[dict] = []
        mode = "general"
        cid = conv_id

        try:
            settings = get_settings(db)
            model = effective_model(settings)
            ts = now_iso()

            if cid is None:
                cid = db.execute(
                    "INSERT INTO conversations "
                    "(title, title_auto, created_at, updated_at) "
                    "VALUES ('New conversation', 1, ?, ?)",
                    (ts, ts),
                ).lastrowid

            prior_rows = db.execute(
                "SELECT role, content, mode FROM messages "
                "WHERE conversation_id=? ORDER BY id DESC LIMIT 24",
                (cid,),
            ).fetchall()[::-1]

            history = []

            for i, row in enumerate(prior_rows):
                row_mode = row["mode"]

                if row_mode is None and row["role"] == "user":
                    for later in prior_rows[i + 1:]:
                        if later["role"] == "assistant":
                            row_mode = later["mode"]
                            break

                if row_mode is None:
                    row_mode = "general"

                if requested_mode == "general":
                    same_mode = row_mode == "general"
                elif requested_mode == "knowledge":
                    same_mode = row_mode in (
                        "grounded",
                        "no_support",
                        "empty_library",
                        "retrieval_only",
                        "knowledge",
                    )
                else:
                    same_mode = row_mode == "research"

                if same_mode:
                    history.append({
                        "role": row["role"],
                        "content": row["content"],
                    })

            history = history[-8:]
            first_exchange = not prior_rows

            user_mode = (
                "research"
                if requested_mode == "research"
                else "grounded"
                if requested_mode == "knowledge"
                else "general"
            )

            db.execute(
                "INSERT INTO messages "
                "(conversation_id, role, content, mode, created_at) "
                "VALUES (?, 'user', ?, ?, ?)",
                (cid, question, user_mode, ts),
            )

            title = None

            if first_exchange:
                title = make_title(question)
                db.execute(
                    "UPDATE conversations SET title=? "
                    "WHERE id=? AND title_auto=1",
                    (title, cid),
                )

            db.execute(
                "UPDATE conversations SET updated_at=? WHERE id=?",
                (ts, cid),
            )
            db.commit()

            yield _sse({
                "type": "start",
                "conversation_id": cid,
                "title": title,
            })

            def finish(text: str, final_sources: list[dict]):
                nonlocal saved

                done = now_iso()

                mid = db.execute(
                    "INSERT INTO messages "
                    "(conversation_id, role, content, sources, mode, created_at) "
                    "VALUES (?, 'assistant', ?, ?, ?, ?)",
                    (
                        cid,
                        text,
                        json.dumps(final_sources) if final_sources else None,
                        mode,
                        done,
                    ),
                ).lastrowid

                db.execute(
                    "UPDATE conversations SET updated_at=? WHERE id=?",
                    (done, cid),
                )

                db.commit()
                saved = True

                return mid, done

            # Creator questions receive a direct answer.
            if creator_question:
                mode = "general"
                text = (
                    "MAEVON was created, developed, and owned by "
                    "Mohib Ullah. MAEVON is a personal AI knowledge assistant."
                )

                yield _sse({
                    "type": "meta",
                    "mode": "general",
                    "sources": [],
                })

                mid, done = finish(text, [])

                yield _sse({"type": "delta", "text": text})
                yield _sse({
                    "type": "done",
                    "message_id": mid,
                    "created_at": done,
                    "sources": [],
                    "content": text,
                })
                return

            greeting = bool(rag.GREETING.match(question))
            hits: list[dict] = []

            # General mode does not search private documents.
            # Knowledge and Research both retrieve document evidence.
            if requested_mode in ("knowledge", "research") and not greeting:
                try:
                    hits, _ = rag.retrieve(
                        db,
                        question,
                        settings,
                        model=model,
                        collection_id=collection_id,
                    )
                except Exception:
                    log.exception("Document retrieval failed")

                    yield _sse({
                        "type": "error",
                        "code": "retrieval_failed",
                        "message": (
                            "Searching your documents failed. "
                            "Please try again."
                        ),
                    })
                    return

            # Greeting messages remain ordinary conversational responses.
            if greeting:
                mode = "general"

            elif requested_mode == "knowledge":
                # Keep the historical mode names so existing frontend
                # source/history handling continues to recognize Knowledge.
                has_docs = rag.library_has_documents(db, collection_id)

                if hits:
                    mode = "grounded"
                elif has_docs:
                    mode = "no_support"
                else:
                    mode = "empty_library"

            elif requested_mode == "research":
                mode = "research"

                # Research must not invent evidence or silently become
                # a general-purpose answer when there are no source passages.
                if not hits:
                    has_docs = rag.library_has_documents(db, collection_id)

                    if has_docs:
                        text = (
                            "I couldn't find relevant passages for this "
                            "research question in the available documents. "
                            "Please upload a more relevant source document "
                            "or refine the research question."
                        )
                    else:
                        text = (
                            "Research mode needs source material. Your "
                            "selected knowledge library does not currently "
                            "contain any processed documents. Please upload "
                            "a PDF, DOCX, or TXT document and try again."
                        )

                    yield _sse({
                        "type": "meta",
                        "mode": "research",
                        "sources": [],
                    })

                    mid, done = finish(text, [])

                    yield _sse({"type": "delta", "text": text})
                    yield _sse({
                        "type": "done",
                        "message_id": mid,
                        "created_at": done,
                        "sources": [],
                        "content": text,
                    })
                    return

            else:
                mode = "general"

            # Provide source metadata whenever document evidence exists.
            sources = rag.source_payload(hits) if hits else []

            yield _sse({
                "type": "meta",
                "mode": mode,
                "sources": sources,
            })

            if not groq_client.is_configured():
                if mode in ("grounded", "no_support", "empty_library"):
                    if hits:
                        text = (
                            "Your document passages were retrieved, but "
                            "AI-generated analysis requires a Groq API key. "
                            "Add one in Settings → AI configuration."
                        )
                        mode = "retrieval_only"
                        mid, done = finish(text, sources)

                        yield _sse({
                            "type": "meta",
                            "mode": mode,
                            "sources": sources,
                        })
                        yield _sse({"type": "delta", "text": text})
                        yield _sse({
                            "type": "done",
                            "message_id": mid,
                            "created_at": done,
                            "sources": sources,
                            "content": text,
                        })
                    else:
                        yield _sse({
                            "type": "error",
                            "code": "missing_key",
                            "message": (
                                "AI answers require a Groq API key. "
                                "Add one in Settings → AI configuration."
                            ),
                        })
                    return

                yield _sse({
                    "type": "error",
                    "code": "missing_key",
                    "message": (
                        "AI features need a Groq API key. "
                        "Add one in Settings → AI configuration."
                    ),
                })
                return

            # Research uses its dedicated evidence-only prompt.
            if mode == "research":
                messages = rag.build_research_messages(question, hits)
                raw_parts = []

                try:
                    for piece in groq_client.stream_chat(
                        messages,
                        model=model,
                    ):
                        raw_parts.append(piece)

                except groq_client.GroqError as exc:
                    yield _sse({
                        "type": "error",
                        "code": exc.code,
                        "message": exc.user_message,
                    })
                    return

                raw = "".join(raw_parts).strip()

                if not raw:
                    yield _sse({
                        "type": "error",
                        "code": "empty",
                        "message": "The research model returned an empty response.",
                    })
                    return

                try:
                    research_result = rag.parse_research(raw, sources)
                    text = _format_research(research_result)

                except Exception:
                    log.exception("Research response validation failed")

                    yield _sse({
                        "type": "error",
                        "code": "research_parse_failed",
                        "message": (
                            "The research response could not be verified. "
                            "Please try again."
                        ),
                    })
                    return

                if not text:
                    text = (
                        "The available evidence was insufficient to produce "
                        "a verified research summary."
                    )

                mid, done = finish(text, sources)

                yield _sse({"type": "delta", "text": text})
                yield _sse({
                    "type": "done",
                    "message_id": mid,
                    "created_at": done,
                    "sources": sources,
                    "content": text,
                })
                return

            # General and Knowledge use the normal conversational stream.
            # In Knowledge, rag.build_messages receives the no_support or
            # empty_library state so it can use general knowledge while
            # clearly disclosing that no document evidence was found.
            messages = rag.build_messages(
                question,
                history,
                hits,
                mode,
            )

            try:
                for piece in groq_client.stream_chat(
                    messages,
                    model=model,
                ):
                    assistant_text.append(piece)

                    yield _sse({
                        "type": "delta",
                        "text": piece,
                    })

            except groq_client.GroqError as exc:
                if assistant_text:
                    finish(
                        "".join(assistant_text)
                        + "\n\n*(response interrupted)*",
                        sources,
                    )

                yield _sse({
                    "type": "error",
                    "code": exc.code,
                    "message": exc.user_message,
                })
                return

            text = "".join(assistant_text).strip()

            if not text:
                yield _sse({
                    "type": "error",
                    "code": "empty",
                    "message": (
                        "The model returned an empty answer. "
                        "Please try again."
                    ),
                })
                return

            if sources:
                text, sources = rag.finalize_citations(text, sources)

            mid, done = finish(text, sources)

            yield _sse({
                "type": "done",
                "message_id": mid,
                "created_at": done,
                "sources": sources,
                "content": text,
            })

        except GeneratorExit:
            if assistant_text and not saved and cid:
                try:
                    stopped = (
                        "".join(assistant_text).strip()
                        + "\n\n*(stopped)*"
                    )

                    db.execute(
                        "INSERT INTO messages "
                        "(conversation_id, role, content, sources, mode, created_at) "
                        "VALUES (?, 'assistant', ?, ?, ?, ?)",
                        (
                            cid,
                            stopped,
                            json.dumps(sources) if sources else None,
                            mode,
                            now_iso(),
                        ),
                    )
                    db.commit()

                except Exception:
                    log.warning(
                        "Could not save stopped message",
                        exc_info=True,
                    )

            raise

        except Exception:
            log.exception("Chat failed")

            yield _sse({
                "type": "error",
                "code": "server_error",
                "message": (
                    "Something went wrong while answering. "
                    "Please try again."
                ),
            })

        finally:
            db.close()

    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
