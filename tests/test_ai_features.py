import json
from types import SimpleNamespace

import pytest
import requests

from app.services import groq_client


def read_stream(resp):
    events = []
    for block in resp.get_data(as_text=True).split("\n\n"):
        if block.startswith("data: "):
            events.append(json.loads(block[6:]))
    return events


@pytest.fixture()
def with_key(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_testkey1234567890abcdef")


def fake_stream(text_pieces):
    def _stream(messages, model, **kw):
        _stream.messages = messages
        for p in text_pieces:
            yield p
    return _stream


def chat(client, message, **extra):
    return client.post("/api/chat/stream", json={"message": message, **extra})


# ---- chat --------------------------------------------------------------------------------

def test_chat_without_key_general_question_explains_missing_key(client):
    ev = read_stream(chat(client, "What is the capital of France?"))
    assert ev[-1]["type"] == "error" and ev[-1]["code"] == "missing_key"
    assert "Groq API key" in ev[-1]["message"]


def test_chat_without_key_still_returns_retrieved_passages(client, txt_doc):
    ev = read_stream(chat(client, "How many vacation days do staff get?"))
    meta = [e for e in ev if e["type"] == "meta"][-1]
    assert meta["mode"] == "retrieval_only" and meta["sources"][0]["filename"] == "policies.txt"
    assert ev[-1]["type"] == "done"


def test_grounded_chat_streams_cites_and_persists(client, txt_doc, with_key, monkeypatch):
    fs = fake_stream(["Staff get 25 days ", "of vacation [S1]. ", "Also see [S9]."])
    monkeypatch.setattr(groq_client, "stream_chat", fs)
    ev = read_stream(chat(client, "How many vacation days do staff get?"))
    kinds = [e["type"] for e in ev]
    assert kinds[0] == "start" and "meta" in kinds and kinds.count("delta") == 3 and kinds[-1] == "done"
    done = ev[-1]
    assert "[S9]" not in done["content"] and "[S1]" in done["content"]
    assert done["sources"][0]["cited"] is True
    # the context sent to the model contained the real passage
    system = fs.messages[0]["content"]
    assert "[S1]" in system and "twenty-five days" in system
    # persisted with sources and an automatic title
    conv_id = ev[0]["conversation_id"]
    data = client.get(f"/api/conversations/{conv_id}").get_json()
    assert [m["role"] for m in data["messages"]] == ["user", "assistant"]
    assert data["messages"][1]["sources"][0]["filename"] == "policies.txt"
    assert data["messages"][1]["mode"] == "grounded"
    assert data["conversation"]["title"].startswith("How many vacation days")


def test_doc_question_without_support_never_calls_model(client, txt_doc, with_key, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("model must not be called")
    monkeypatch.setattr(groq_client, "stream_chat", boom)
    monkeypatch.setattr(groq_client, "chat_completion", boom)
    ev = read_stream(chat(client, "What does my document say about quantum chromodynamics?"))
    assert [e for e in ev if e["type"] == "meta"][-1]["mode"] == "no_support"
    assert "couldn't find anything relevant" in "".join(e.get("text", "") for e in ev)


def test_empty_library_doc_question(client, with_key):
    ev = read_stream(chat(client, "Summarize my uploaded documents"))
    assert "empty" in "".join(e.get("text", "") for e in ev)


def test_general_question_uses_general_prompt_and_no_sources(client, txt_doc, with_key, monkeypatch):
    fs = fake_stream(["Paris."])
    monkeypatch.setattr(groq_client, "stream_chat", fs)
    ev = read_stream(chat(client, "What is the capital of France?"))
    assert [e for e in ev if e["type"] == "meta"][-1]["mode"] == "general"
    assert ev[-1]["sources"] == []
    assert "no passages from the user's documents" in fs.messages[0]["content"]


def test_provider_error_is_reported_cleanly(client, txt_doc, with_key, monkeypatch):
    def failing(messages, model, **kw):
        raise groq_client.GroqError("Groq's rate limit was reached. Wait a moment and try again.", "rate_limited", 429)
        yield  # pragma: no cover
    monkeypatch.setattr(groq_client, "stream_chat", failing)
    ev = read_stream(chat(client, "How many vacation days do staff get?"))
    assert ev[-1]["type"] == "error" and ev[-1]["code"] == "rate_limited"
    assert "Traceback" not in json.dumps(ev)


def test_conversation_management(client):
    cid = client.post("/api/conversations").get_json()["conversation"]["id"]
    assert client.put(f"/api/conversations/{cid}", json={"title": "Renamed"}).status_code == 200
    assert client.put(f"/api/conversations/{cid}", json={"title": ""}).status_code == 400
    assert client.get("/api/conversations").get_json()["conversations"][0]["title"] == "Renamed"
    read_stream(chat(client, "hello there friend", conversation_id=cid))
    assert len(client.get(f"/api/conversations/{cid}").get_json()["messages"]) >= 1
    assert client.delete(f"/api/conversations/{cid}/messages").status_code == 200
    assert client.get(f"/api/conversations/{cid}").get_json()["messages"] == []
    assert client.delete(f"/api/conversations/{cid}").status_code == 200
    assert client.get(f"/api/conversations/{cid}").status_code == 404
    assert chat(client, "hi", conversation_id=9999).status_code == 404
    assert chat(client, "   ").status_code == 400


def test_conversation_search(client):
    read_stream(chat(client, "Tell me about volcanoes please"))
    assert len(client.get("/api/conversations?q=volcano").get_json()["conversations"]) == 1
    assert client.get("/api/conversations?q=zzzz").get_json()["conversations"] == []


# ---- research ----------------------------------------------------------------------------

def test_research_drops_fabricated_quotes_and_bad_refs(client, txt_doc, with_key, monkeypatch):
    real = "Full-time staff accrue twenty-five days of paid vacation per year."
    payload = {
        "summary": "Staff accrue 25 days [S1].",
        "key_findings": [{"finding": "25 days per year", "sources": [1]}, {"finding": "ghost", "sources": [42]}],
        "quotations": [{"quote": real, "source": 1},
                       {"quote": "Employees may take unlimited vacation whenever they like.", "source": 1}],
        "limitations": "Only one document.",
        "follow_up_questions": ["What about sick leave?"],
    }
    monkeypatch.setattr(groq_client, "chat_completion", lambda *a, **k: json.dumps(payload))
    r = client.post("/api/research", json={"question": "How much vacation do employees get?"}).get_json()
    a = r["result"]["analysis"]
    assert [q["quote"] for q in a["quotations"]] == [real]
    assert len(a["key_findings"]) == 1 and a["unverified_items_removed"] == 2
    assert r["result"]["evidence"][0]["cited"] is True
    assert r["saved"] and client.get(f"/api/research/{r['session']['id']}").status_code == 200
    assert len(client.get("/api/research").get_json()["sessions"]) == 1
    assert client.delete(f"/api/research/{r['session']['id']}").status_code == 200


def test_research_without_key_returns_evidence_only(client, txt_doc):
    r = client.post("/api/research", json={"question": "How much vacation do employees get?"}).get_json()
    assert r["result"]["analysis"] is None and r["result"]["evidence"] and "Groq API key" in r["result"]["notice"]


def test_research_no_evidence_is_not_analysed(client, txt_doc, with_key, monkeypatch):
    monkeypatch.setattr(groq_client, "chat_completion", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    r = client.post("/api/research", json={"question": "quantum chromodynamics gluon plasma physics"}).get_json()
    assert r["result"]["evidence"] == [] and r["saved"] is False
    assert client.post("/api/research", json={"question": "hi"}).status_code == 400


def test_research_handles_garbage_model_output(client, txt_doc, with_key, monkeypatch):
    monkeypatch.setattr(groq_client, "chat_completion", lambda *a, **k: "I refuse to output JSON")
    r = client.post("/api/research", json={"question": "How much vacation do employees get?"}).get_json()
    assert r["result"]["analysis"] is None and "expected format" in r["result"]["notice"]


# ---- sources ------------------------------------------------------------------------------

def test_sources_aggregate_real_retrievals_only(client, txt_doc, with_key, monkeypatch):
    monkeypatch.setattr(groq_client, "stream_chat", fake_stream(["25 days [S1]"]))
    read_stream(chat(client, "How many vacation days do staff get?"))
    src = client.get("/api/sources").get_json()["sources"]
    assert src and all(s["filename"] == "policies.txt" and s["origin"]["type"] == "conversation" for s in src)
    assert src[0]["document_exists"] is True and src[0]["page"] is None  # txt has no pages: never invented
    assert client.get("/api/sources?q=nomatchatall").get_json()["sources"] == []
    client.delete(f"/api/documents/{txt_doc}")
    assert client.get("/api/sources").get_json()["sources"][0]["document_exists"] is False


# ---- groq client error mapping --------------------------------------------------------------

class FakeResp:
    def __init__(self, status, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body or {}, headers or {}
    def json(self): return self._body
    def close(self): pass


@pytest.mark.parametrize("status,body,code", [
    (401, {"error": {"message": "Invalid API Key"}}, "auth_failed"),
    (404, {"error": {"message": "model_not_found"}}, "model_unavailable"),
    (400, {"error": {"message": "The model `x` has been decommissioned"}}, "model_unavailable"),
    (413, {}, "too_large"),
    (503, {}, "provider_down"),
])
def test_groq_http_errors_are_mapped(monkeypatch, with_key, status, body, code):
    monkeypatch.setattr(requests, "request", lambda *a, **k: FakeResp(status, body))
    with pytest.raises(groq_client.GroqError) as ei:
        groq_client.chat_completion([{"role": "user", "content": "x"}], model="m")
    assert ei.value.code == code and "gsk_" not in ei.value.user_message


def test_groq_rate_limit_and_network_errors(monkeypatch, with_key):
    monkeypatch.setattr(requests, "request", lambda *a, **k: FakeResp(429, {}, {"retry-after": "30"}))
    with pytest.raises(groq_client.GroqError) as ei:
        groq_client.chat_completion([], model="m")
    assert ei.value.code == "rate_limited" and "30" in ei.value.user_message

    def conn(*a, **k): raise requests.ConnectionError("down")
    monkeypatch.setattr(requests, "request", conn)
    with pytest.raises(groq_client.GroqError) as ei:
        groq_client.chat_completion([], model="m")
    assert ei.value.code == "network"

    def slow(*a, **k): raise requests.Timeout()
    monkeypatch.setattr(requests, "request", slow)
    with pytest.raises(groq_client.GroqError) as ei:
        groq_client.chat_completion([], model="m")
    assert ei.value.code == "timeout"


def test_groq_streaming_parser(monkeypatch, with_key):
    class S(FakeResp):
        encoding = None
        def iter_lines(self, decode_unicode=True):
            yield 'data: {"choices":[{"delta":{"content":"Hel"}}]}'
            yield ""
            yield 'data: {"choices":[{"delta":{}}]}'
            yield 'data: {"choices":[{"delta":{"content":"lo"}}]}'
            yield "data: [DONE]"
    monkeypatch.setattr(requests, "request", lambda *a, **k: S(200))
    assert "".join(groq_client.stream_chat([], model="m")) == "Hello"


def test_groq_chat_completion_parsing(monkeypatch, with_key):
    monkeypatch.setattr(requests, "request",
                        lambda *a, **k: FakeResp(200, {"choices": [{"message": {"content": "hi"}}]}))
    assert groq_client.chat_completion([], model="m") == "hi"
    monkeypatch.setattr(requests, "request", lambda *a, **k: FakeResp(200, {"weird": 1}))
    with pytest.raises(groq_client.GroqError):
        groq_client.chat_completion([], model="m")


def test_missing_or_placeholder_key_detected(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert not groq_client.is_configured()
    monkeypatch.setenv("GROQ_API_KEY", "your_groq_api_key_here")
    assert not groq_client.is_configured()
    with pytest.raises(groq_client.GroqError) as ei:
        groq_client.chat_completion([], model="m")
    assert ei.value.code == "missing_key"
