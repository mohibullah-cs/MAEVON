
"""Research Workspace: evidence retrieval + structured, verifiable analysis."""
from __future__ import annotations

import json
import logging
import re

from flask import jsonify, request

from ..db import get_db
from ..services import groq_client, rag
from ..services.settings import effective_model, get_settings
from ..utils import api_error, now_iso
from . import bp

log = logging.getLogger("maevon.research")


def _session(r, full=True) -> dict:
    result = json.loads(r["result"])
    out = {
        "id": r["id"],
        "question": r["question"],
        "collection_id": r["collection_id"],
        "created_at": r["created_at"],
    }

    if full:
        out["result"] = result
    else:
        out["evidence_count"] = len(result.get("evidence", []))
        out["has_analysis"] = bool(result.get("analysis"))

    return out


@bp.post("/research")
def run_research():
    body = request.get_json(silent=True) or {}

    question = " ".join(str(body.get("question", "")).split())

    if len(question) < 5:
        return api_error(
            "Describe your research question in a few words.", 400
        )

    if len(question) > 1000:
        return api_error(
            "Research questions can be up to 1000 characters.", 400
        )

    cid = (
        body.get("collection_id")
        if isinstance(body.get("collection_id"), int)
        else None
    )

    db = get_db()
    settings = get_settings(db)
    model = effective_model(settings)

    k = min(max(settings["top_k"] * 2, 8), 14)

    try:
        hits, _ = rag.retrieve(
            db,
            question,
            settings,
            model=model,
            collection_id=cid,
            top_k=k,
        )
    except Exception:
        log.exception("Research retrieval failed")
        return api_error(
            "Searching your documents failed. Please try again.", 500
        )

    sources = rag.source_payload(hits)

    result = {
        "evidence": sources,
        "analysis": None,
        "notice": None,
        "model": None,
    }

    if not hits:
        result["notice"] = (
            "Your library is empty. Upload documents first."
            if not rag.library_has_documents(db, cid)
            else (
                "No passages in your documents were relevant enough "
                "to this question, so no analysis was generated."
            )
        )

        return jsonify(
            saved=False,
            session=None,
            result=result,
        )

    if not groq_client.is_configured():
        result["notice"] = (
            "AI analysis is unavailable right now. "
            "The retrieved evidence is shown below."
            if groq_client.key_locked()
            else (
                "AI analysis needs a Groq API key "
                "(Settings → AI configuration). "
                "The retrieved evidence is shown below."
            )
        )

    else:
        try:
            raw = groq_client.chat_completion(
                rag.build_research_messages(question, hits),
                model=model,
                temperature=0.1,
                max_tokens=2200,
                json_mode=True,
                timeout=90,
            )

            analysis = rag.parse_research(raw, sources)

            # Keep only passages actually referenced by the final analysis.
            # Citation numbers are then renumbered to match the evidence
            # displayed in the Research Workshop.
            cited_refs = sorted({
                source["ref"]
                for source in sources
                if source.get("cited")
            })

            if cited_refs:
                ref_map = {
                    old: new
                    for new, old in enumerate(cited_refs, start=1)
                }

                # Update inline citations in the summary.
                analysis["summary"] = re.sub(
                    r"\[S(\d+)\]",
                    lambda match: (
                        f"[S{ref_map[int(match.group(1))]}]"
                        if int(match.group(1)) in ref_map
                        else ""
                    ),
                    analysis["summary"],
                )

                # Update key finding references.
                for finding in analysis["key_findings"]:
                    finding["sources"] = [
                        ref_map[n]
                        for n in finding["sources"]
                        if n in ref_map
                    ]

                # Update quotation references.
                for quotation in analysis["quotations"]:
                    if quotation["source"] in ref_map:
                        quotation["source"] = ref_map[
                            quotation["source"]
                        ]

                # Return only cited evidence to the frontend.
                result["evidence"] = [
                    {
                        **source,
                        "ref": ref_map[source["ref"]],
                        "cited": True,
                    }
                    for source in sources
                    if source["ref"] in ref_map
                ]

                result["analysis"] = analysis
                result["model"] = model

            else:
                result["evidence"] = []
                result["notice"] = (
                    "The analysis did not provide verifiable document "
                    "citations, so MAEVON did not accept it as a supported "
                    "analysis. Try again or rephrase your research question."
                )

        except groq_client.GroqError as exc:
            result["notice"] = exc.user_message

        except (ValueError, KeyError):
            log.warning(
                "Research output was not valid JSON",
                exc_info=True,
            )

            result["notice"] = (
                "The model's answer couldn't be read in the expected "
                "format. The evidence is shown below; try again."
            )

        except Exception:
            log.exception("Research analysis failed")

            result["notice"] = (
                "The analysis failed unexpectedly. "
                "The evidence is shown below."
            )

    cur = db.execute(
        """
        INSERT INTO research_sessions
        (question, collection_id, result, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (
            question,
            cid,
            json.dumps(result),
            now_iso(),
        ),
    )

    db.commit()

    row = db.execute(
        "SELECT * FROM research_sessions WHERE id=?",
        (cur.lastrowid,),
    ).fetchone()

    return jsonify(
        saved=True,
        session=_session(row),
        result=result,
    )


@bp.get("/research")
def list_research():
    rows = get_db().execute(
        "SELECT * FROM research_sessions ORDER BY id DESC LIMIT 100"
    ).fetchall()

    return jsonify(
        sessions=[
            _session(row, full=False)
            for row in rows
        ]
    )


@bp.get("/research/<int:sid>")
def get_research(sid: int):
    row = get_db().execute(
        "SELECT * FROM research_sessions WHERE id=?",
        (sid,),
    ).fetchone()

    if row is None:
        return api_error(
            "Research session not found.",
            404,
            "not_found",
        )

    return jsonify(session=_session(row))


@bp.delete("/research/<int:sid>")
def delete_research(sid: int):
    db = get_db()

    cur = db.execute(
        "DELETE FROM research_sessions WHERE id=?",
        (sid,),
    )

    db.commit()

    if cur.rowcount == 0:
        return api_error(
            "Research session not found.",
            404,
            "not_found",
        )

    return jsonify(ok=True)
