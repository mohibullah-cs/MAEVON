import io

from conftest import TXT_SAMPLE, make_docx, make_pdf, upload


def test_upload_txt_pdf_docx_all_processed(client):
    pdf = make_pdf(["Page one talks about neural networks and gradient descent.",
                    "Page two covers the French Revolution of 1789 in detail."])
    docx = make_docx(["Plants convert sunlight into chemical energy through photosynthesis in chloroplasts."])
    for name, data in (("a.txt", TXT_SAMPLE.encode()), ("b.pdf", pdf), ("c.docx", docx)):
        r = upload(client, name, data)
        assert r.status_code == 200, r.get_json()
    docs = client.get("/api/documents").get_json()["documents"]
    assert {d["file_type"] for d in docs} == {"txt", "pdf", "docx"}
    assert all(d["status"] == "ready" and d["chunk_count"] > 0 for d in docs)
    pdf_doc = next(d for d in docs if d["file_type"] == "pdf")
    assert pdf_doc["page_count"] == 2


def test_pdf_chunks_keep_real_page_numbers(client):
    pdf = make_pdf(["Alpha content about volcanoes and magma chambers.",
                    "Beta content about the French Revolution and the Bastille."])
    upload(client, "p.pdf", pdf)
    hits = client.post("/api/search", json={"query": "Bastille revolution"}).get_json()["results"]
    assert hits and hits[0]["page"] == 2


def test_docx_table_text_is_extracted(client):
    upload(client, "c.docx", make_docx(["Intro paragraph about plants."]))
    hits = client.post("/api/search", json={"query": "photosynthesis efficiency"}).get_json()["results"]
    assert hits and "Photosynthesis" in hits[0]["text"]


def test_rejects_unsupported_extension(client):
    r = upload(client, "malware.exe", b"MZ....")
    assert r.status_code == 400
    assert "Unsupported" in r.get_json()["results"][0]["error"]


def test_rejects_fake_pdf(client):
    r = upload(client, "fake.pdf", b"this is not a pdf at all")
    assert r.status_code == 400
    assert "valid PDF" in r.get_json()["results"][0]["error"]


def test_rejects_fake_docx(client):
    r = upload(client, "fake.docx", b"PK\x03\x04 but not a real docx")
    assert r.status_code == 400


def test_rejects_oversized_file(client):
    r = upload(client, "big.txt", b"a" * (1024 * 1024 + 10))
    assert r.status_code == 400
    assert "limit" in r.get_json()["results"][0]["error"]


def test_rejects_empty_file(client):
    assert upload(client, "empty.txt", b"").status_code == 400


def test_duplicate_detected(client, txt_doc):
    r = upload(client, "copy-of-policies.txt", TXT_SAMPLE.encode())
    res = r.get_json()["results"][0]
    assert r.status_code == 400 and res["duplicate"] and res["document_id"] == txt_doc


def test_scanned_pdf_without_text_is_marked_failed_not_ready(client):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.rect(50, 50, 100, 100)  # drawing only, no text
    c.showPage()
    c.save()
    r = upload(client, "scan.pdf", buf.getvalue())
    doc = client.get(f"/api/documents/{r.get_json()['results'][0]['document_id']}").get_json()["document"]
    assert doc["status"] == "failed" and "scanned" in doc["error"].lower() and doc["chunk_count"] == 0


def test_delete_removes_chunks_file_and_collection_links(client, app, txt_doc):
    cid = client.post("/api/collections", json={"name": "Work"}).get_json()["collection"]["id"]
    client.post(f"/api/collections/{cid}/documents", json={"document_ids": [txt_doc]})
    stored = next(app.config["UPLOAD_DIR"].iterdir())
    assert client.delete(f"/api/documents/{txt_doc}").status_code == 200
    assert not stored.exists()
    from app.db import connect
    db = connect(app.config["DB_PATH"])
    assert db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM collection_documents").fetchone()[0] == 0
    assert client.get(f"/api/documents/{txt_doc}").status_code == 404
    assert client.post("/api/search", json={"query": "passwords"}).get_json()["count"] == 0


def test_reindex_rebuilds_chunks(client, txt_doc):
    before = client.get(f"/api/documents/{txt_doc}").get_json()["document"]["chunk_count"]
    client.put("/api/settings", json={"chunk_size": 300, "chunk_overlap": 50})
    assert client.post(f"/api/documents/{txt_doc}/reindex").status_code == 200
    after = client.get(f"/api/documents/{txt_doc}").get_json()["document"]
    assert after["status"] == "ready" and after["chunk_count"] > before


def test_filename_path_traversal_is_neutralised(client, app):
    r = upload(client, "../../etc/passwd.txt", b"harmless text content for the test")
    assert r.status_code == 200
    doc = client.get("/api/documents").get_json()["documents"][0]
    assert doc["filename"] == "passwd.txt"
    stored = [p.name for p in app.config["UPLOAD_DIR"].iterdir()]
    assert len(stored) == 1 and ".." not in stored[0] and "/" not in stored[0]
    assert not (app.config["DATA_DIR"].parent / "etc").exists()


def test_download_original_file(client, txt_doc):
    r = client.get(f"/api/documents/{txt_doc}/file")
    assert r.status_code == 200 and b"Quarterly Security Policy" in r.data


def test_search_filter_by_name_and_status(client, txt_doc):
    assert len(client.get("/api/documents?q=polic").get_json()["documents"]) == 1
    assert len(client.get("/api/documents?q=zzz").get_json()["documents"]) == 0
    assert len(client.get("/api/documents?status=failed").get_json()["documents"]) == 0
    assert len(client.get("/api/documents?q=%25").get_json()["documents"]) == 0  # wildcard is escaped
