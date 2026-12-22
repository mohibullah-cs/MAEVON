from conftest import TXT_SAMPLE, make_docx, upload

from app.services import rag
from app.services.chunking import chunk_text
from app.services.embeddings import EMBEDDER
from app.services.extraction import clean_text


def test_clean_text_rejoins_hyphenation_and_collapses_whitespace():
    assert clean_text("inter-\nnational   trade\n\n\n\nnext\x00 para") == "international trade\n\nnext para"


def test_chunking_respects_size_and_overlap():
    sentences = [f"Sentence number {i} talks about subject {i} in some detail." for i in range(60)]
    chunks = chunk_text(" ".join(sentences), size=400, overlap=100)
    assert len(chunks) > 3
    assert all(len(c) <= 400 for c in chunks)
    # overlap: the end of one chunk reappears at the start of the next
    assert any(chunks[i].split(". ")[-1][:20] in chunks[i + 1] for i in range(len(chunks) - 1))
    assert "Sentence number 0 " in chunks[0] and "Sentence number 59 " in chunks[-1]


def test_chunking_splits_giant_sentence():
    chunks = chunk_text("word " * 1000, size=300, overlap=50)
    assert all(len(c) <= 300 for c in chunks) and len(chunks) > 5


def test_embedding_is_deterministic_and_normalised():
    a, b = EMBEDDER.embed("password rotation policy"), EMBEDDER.embed("password rotation policy")
    assert (a == b).all()
    assert abs(float((a * a).sum()) - 1.0) < 1e-5
    assert EMBEDDER.dim == 2048 and EMBEDDER.from_bytes(EMBEDDER.to_bytes(a)).shape == (2048,)


def test_related_text_scores_higher_than_unrelated():
    q = EMBEDDER.embed("how often must employees change passwords")
    near = EMBEDDER.embed("All employees must rotate their passwords every ninety days.")
    far = EMBEDDER.embed("Full-time staff accrue twenty-five days of paid vacation per year.")
    assert float(q @ near) > float(q @ far) + 0.1


def test_semantic_search_ranks_correct_passage_first(client, txt_doc):
    res = client.post("/api/search", json={"query": "how many vacation days do staff get"}).get_json()
    assert res["count"] >= 1 and "vacation" in res["results"][0]["text"].lower()
    res = client.post("/api/search", json={"query": "multi-factor authentication"}).get_json()
    assert "authentication" in res["results"][0]["text"].lower()
    assert res["results"][0]["filename"] == "policies.txt"


def test_search_unrelated_query_returns_nothing(client, txt_doc):
    res = client.post("/api/search", json={"query": "quantum chromodynamics gluon plasma"}).get_json()
    assert res["count"] == 0


def test_search_validation(client):
    assert client.post("/api/search", json={"query": "  "}).status_code == 400
    assert client.post("/api/search", json={"query": "x" * 501}).status_code == 400


def test_search_filters_by_collection_and_document(client, txt_doc):
    upload(client, "bio.docx", make_docx(["Photosynthesis converts sunlight into sugar inside chloroplasts."]))
    docs = client.get("/api/documents").get_json()["documents"]
    bio = next(d for d in docs if d["file_type"] == "docx")["id"]
    cid = client.post("/api/collections", json={"name": "Biology"}).get_json()["collection"]["id"]
    client.post(f"/api/collections/{cid}/documents", json={"document_ids": [bio]})
    inside = client.post("/api/search", json={"query": "sunlight photosynthesis", "collection_id": cid}).get_json()
    assert inside["count"] >= 1 and {r["document_id"] for r in inside["results"]} == {bio}
    outside = client.post("/api/search", json={"query": "passwords", "collection_id": cid}).get_json()
    assert outside["count"] == 0
    only_txt = client.post("/api/search", json={"query": "sunlight photosynthesis", "document_id": txt_doc}).get_json()
    assert only_txt["count"] == 0
    typed = client.post("/api/search", json={"query": "passwords", "file_types": ["docx"]}).get_json()
    assert typed["count"] == 0


def test_mode_decision():
    assert rag.decide_mode("anything", [{"x": 1}], True) == "grounded"
    assert rag.decide_mode("What does my document say about refunds?", [], True) == "no_support"
    assert rag.decide_mode("Summarize my uploaded files", [], False) == "empty_library"
    assert rag.decide_mode("What is the capital of France?", [], True) == "general"


def test_finalize_citations_strips_invalid_markers():
    sources = [{"ref": 1, "cited": False}, {"ref": 2, "cited": False}]
    text, out = rag.finalize_citations("Fact A [S1]. Fact B [S7].", sources)
    assert "[S7]" not in text and "[S1]" in text
    assert out[0]["cited"] and not out[1]["cited"]


def test_data_survives_restart(data_dir, monkeypatch, txt_doc, client, app):
    from app import create_app
    client.post("/api/collections", json={"name": "Persisted"})
    app2 = create_app({"DATA_DIR": data_dir, "SYNC_PROCESSING": True, "TESTING": True})
    c2 = app2.test_client()
    assert len(c2.get("/api/documents").get_json()["documents"]) == 1
    assert c2.get("/api/collections").get_json()["collections"][0]["name"] == "Persisted"
    assert c2.post("/api/search", json={"query": "vacation days"}).get_json()["count"] >= 1
