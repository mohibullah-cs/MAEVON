"""End-to-end tests of the real HTTP/SSE code path against a local Groq-compatible mock server."""
import json

import pytest

import mock_groq
from conftest import upload
from test_ai_features import read_stream


@pytest.fixture(scope="module")
def mock_url():
    srv, url = mock_groq.start()
    yield url
    srv.shutdown()


@pytest.fixture()
def live(monkeypatch, mock_url):
    monkeypatch.setenv("GROQ_BASE_URL", mock_url)
    monkeypatch.setenv("GROQ_API_KEY", mock_groq.VALID_KEY)


def test_full_grounded_chat_over_real_http(client, txt_doc, live):
    r = client.post("/api/chat/stream", json={"message": "How many vacation days do staff get?"})
    ev = read_stream(r)
    assert sum(e["type"] == "delta" for e in ev) > 3, "answer should arrive as several streamed chunks"
    done = ev[-1]
    assert done["type"] == "done" and "[S1]" in done["content"] and "[S99]" not in done["content"]
    assert done["sources"][0]["cited"] and done["sources"][0]["filename"] == "policies.txt"
    saved = client.get(f"/api/conversations/{ev[0]['conversation_id']}").get_json()["messages"]
    assert saved[1]["content"] == done["content"] and saved[1]["sources"][0]["cited"]


def test_general_chat_over_real_http(client, live):
    ev = read_stream(client.post("/api/chat/stream", json={"message": "What is the capital of France?"}))
    assert ev[-1]["type"] == "done" and ev[-1]["content"] == "General answer." and ev[-1]["sources"] == []


def test_bad_key_gives_auth_message(client, monkeypatch, mock_url):
    monkeypatch.setenv("GROQ_BASE_URL", mock_url)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_wrongkey1234567890abc")
    ev = read_stream(client.post("/api/chat/stream", json={"message": "What is the capital of France?"}))
    assert ev[-1]["code"] == "auth_failed" and "rejected the API key" in ev[-1]["message"]
    r = client.post("/api/settings/test-connection", json={})
    assert r.status_code == 502 and r.get_json()["error"]["code"] == "auth_failed"


def test_retired_model_message(client, live):
    client.put("/api/settings", json={"model": "retired-model"})
    ev = read_stream(client.post("/api/chat/stream", json={"message": "What is the capital of France?"}))
    assert ev[-1]["code"] == "model_unavailable" and "retired-model" in ev[-1]["message"]


def test_connection_test_and_model_list(client, live):
    r = client.post("/api/settings/test-connection", json={"model": "mock-llama"}).get_json()
    assert r["ok"] and r["model"] == "mock-llama" and r["latency_ms"] >= 0
    assert client.get("/api/settings/models").get_json()["models"] == ["mock-llama", "zeta-model"]  # whisper filtered out


def test_research_verifies_quotes_over_real_http(client, txt_doc, live):
    r = client.post("/api/research", json={"question": "What is the vacation policy for staff?"}).get_json()
    a = r["result"]["analysis"]
    assert a and len(a["quotations"]) == 1, "the invented quotation must be dropped, the real one kept"
    assert a["unverified_items_removed"] == 1
    real = a["quotations"][0]["quote"]
    assert real in r["result"]["evidence"][a["quotations"][0]["source"] - 1]["text"]


@pytest.mark.real_expand
def test_query_expansion_over_real_http(client, live):
    upload(client, "leave.txt", b"Annual leave entitlement: every employee receives thirty days of holiday per calendar year.")
    r = client.post("/api/search", json={"query": "vacation allowance", "expand": True}).get_json()
    assert r["expanded_terms"] == "holiday, leave, time off"
    assert r["count"] >= 1 and "holiday" in r["results"][0]["text"], "synonyms should bridge different wording"
    off = client.post("/api/search", json={"query": "vacation allowance", "expand": False}).get_json()
    assert off["count"] == 0
