import json

from conftest import upload

from app.services import groq_client


# ---- collections -----------------------------------------------------------------------------

def test_collection_lifecycle(client, txt_doc):
    r = client.post("/api/collections", json={"name": "  Policies  ", "description": "HR docs"})
    assert r.status_code == 201
    cid = r.get_json()["collection"]["id"]
    assert client.post("/api/collections", json={"name": "policies"}).status_code == 409  # case-insensitive
    assert client.post("/api/collections", json={"name": ""}).status_code == 400
    assert client.post(f"/api/collections/{cid}/documents", json={"document_ids": [txt_doc, 999]}).get_json()["added"] == 1
    detail = client.get(f"/api/collections/{cid}").get_json()
    assert detail["collection"]["document_count"] == 1 and detail["documents"][0]["id"] == txt_doc
    assert client.put(f"/api/collections/{cid}", json={"name": "HR"}).get_json()["collection"]["name"] == "HR"
    assert client.get(f"/api/documents?collection_id={cid}").get_json()["count"] == 1
    assert client.put(f"/api/documents/{txt_doc}/collections", json={"collection_ids": []}).status_code == 200
    assert client.get(f"/api/collections/{cid}").get_json()["documents"] == []
    client.post(f"/api/collections/{cid}/documents", json={"document_ids": [txt_doc]})
    assert client.delete(f"/api/collections/{cid}/documents/{txt_doc}").status_code == 200
    assert client.delete(f"/api/collections/{cid}/documents/{txt_doc}").status_code == 404
    assert client.delete(f"/api/collections/{cid}").status_code == 200
    assert client.get(f"/api/documents/{txt_doc}").status_code == 200  # document survives
    assert client.get(f"/api/collections/{cid}").status_code == 404


def test_upload_directly_into_collection(client):
    cid = client.post("/api/collections", json={"name": "Inbox"}).get_json()["collection"]["id"]
    upload(client, "n.txt", b"A short note about rivers and lakes and streams.", collection_id=str(cid))
    assert client.get(f"/api/collections/{cid}").get_json()["collection"]["document_count"] == 1


# ---- dashboard / status / suggestions ----------------------------------------------------------

def test_dashboard_is_empty_then_reflects_real_data(client, txt_doc):
    d = client.get("/api/dashboard").get_json()
    assert d["stats"]["documents"] == 1 and d["stats"]["documents_ready"] == 1 and d["stats"]["collections"] == 0
    assert sum(d["activity"]["documents"]) == 1 and len(d["activity"]["labels"]) == 14
    assert d["types"] == {"txt": 1} and d["recent"]["documents"][0]["filename"] == "policies.txt"
    client.post("/api/search", json={"query": "passwords"})
    assert client.get("/api/dashboard").get_json()["stats"]["searches_total"] == 1


def test_dashboard_zero_state(client):
    d = client.get("/api/dashboard").get_json()
    assert d["stats"]["documents"] == 0 and sum(d["activity"]["messages"]) == 0 and d["recent"]["documents"] == []


def test_suggestions_come_from_real_documents(client, txt_doc):
    assert client.get("/api/suggestions").get_json()["suggestions"][0] == "Summarize “policies.txt”"


def test_suggestions_empty_library(client):
    assert client.get("/api/suggestions").get_json() == {"suggestions": [], "has_documents": False}


# ---- settings & secrets --------------------------------------------------------------------------

def test_settings_validation(client):
    assert client.put("/api/settings", json={"chunk_size": 10}).status_code == 400
    assert client.put("/api/settings", json={"chunk_size": 900, "chunk_overlap": 800}).status_code == 400
    assert client.put("/api/settings", json={"top_k": 99}).status_code == 400
    assert client.put("/api/settings", json={"accent": "gold"}).status_code == 400
    assert client.put("/api/settings", json={"model": "bad model!!"}).status_code == 400
    ok = client.put("/api/settings", json={"top_k": 4, "user_name": "Mohib", "accent": "orchid"})
    assert ok.status_code == 200 and ok.get_json()["settings"]["top_k"] == 4
    assert client.get("/api/settings").get_json()["settings"]["user_name"] == "Mohib"


def test_api_key_is_masked_and_never_returned(client, app, monkeypatch, tmp_path):
    secret = "gsk_ABCDEFGHIJKLMNOPQRSTUVWXYZ123456"
    assert client.put("/api/settings/api-key", json={"api_key": "short"}).status_code == 400
    r = client.put("/api/settings/api-key", json={"api_key": secret})
    assert r.status_code == 200 and r.get_json()["ai"]["configured"] is True
    for path in ("/api/settings", "/api/status", "/api/dashboard"):
        body = client.get(path).get_data(as_text=True)
        assert secret not in body and "ABCDEFGHIJKLMNOPQRSTUVWXYZ12" not in body
    assert client.get("/api/settings").get_json()["ai"]["key_hint"].startswith("gsk_••")
    env = (app.config["DATA_DIR"].parent / "test.env").read_text()
    assert f"GROQ_API_KEY={secret}" in env
    assert client.delete("/api/settings/api-key").get_json()["ai"]["configured"] is False
    assert "GROQ_API_KEY" not in (app.config["DATA_DIR"].parent / "test.env").read_text()


def test_log_never_contains_key(client, app, monkeypatch):
    import logging
    secret = "gsk_SECRETSECRETSECRET123456"
    logging.getLogger("maevon").warning("auth header was Bearer %s and key %s", secret, secret)
    for h in logging.getLogger("maevon").handlers:
        h.flush()
    text = (app.config["LOG_DIR"] / "maevon.log").read_text()
    assert secret not in text and "[redacted]" in text


def test_test_connection_and_models_without_key(client):
    r = client.post("/api/settings/test-connection", json={})
    assert r.status_code == 400 and r.get_json()["error"]["code"] == "missing_key"
    assert client.get("/api/settings/models").status_code == 400


def test_test_connection_with_key(client, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_testkey1234567890abcdef")
    monkeypatch.setattr(groq_client, "chat_completion", lambda *a, **k: "ok")
    r = client.post("/api/settings/test-connection", json={"model": "llama-test"})
    assert r.status_code == 200 and r.get_json()["model"] == "llama-test"
    monkeypatch.setattr(groq_client, "list_models", lambda: ["a-model", "b-model"])
    assert client.get("/api/settings/models").get_json()["models"] == ["a-model", "b-model"]


# ---- security / pages / errors ---------------------------------------------------------------------

def test_cross_origin_writes_are_blocked(client):
    r = client.post("/api/collections", json={"name": "x"}, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403
    ok = client.post("/api/collections", json={"name": "x"}, headers={"Origin": "http://localhost"})
    assert ok.status_code == 201


def test_security_headers_and_json_errors(client):
    r = client.get("/")
    assert r.headers["X-Content-Type-Options"] == "nosniff" and "frame-ancestors" in r.headers["Content-Security-Policy"]
    e = client.get("/api/nope")
    assert e.status_code == 404 and e.get_json()["error"]["code"] and "Traceback" not in e.get_data(as_text=True)
    assert client.delete("/api/documents/9999").status_code == 404
    assert client.put("/api/settings", data="not json", content_type="text/plain").status_code == 400


def test_server_errors_hide_tracebacks(app, client, monkeypatch):
    import app.routes.system as system
    monkeypatch.setattr(system, "_ai_state", lambda s: 1 / 0)
    app.config["PROPAGATE_EXCEPTIONS"] = False
    r = client.get("/api/status")
    assert r.status_code == 500 and "ZeroDivision" not in r.get_data(as_text=True)


def test_shell_page_and_assets_served(client):
    html = client.get("/").get_data(as_text=True)
    for label in ("Dashboard", "AI Assistant", "Knowledge Library", "Research Workspace", "Search",
                  "Collections", "Sources", "History", "Settings", "Help Center", "Created by Mohib Ullah"):
        assert label in html, label
    for asset in ("css/maevon.css", "js/core.js", "js/dashboard.js", "js/assistant.js", "js/library.js",
                  "js/knowledge.js", "js/settings.js", "img/brand/maevon-mark.svg", "img/brand/favicon.svg"):
        assert client.get(f"/static/{asset}").status_code == 200, asset
    assert client.get("/healthz").get_json()["status"] == "ok"


def test_failed_processing_never_reported_ready(client, app, monkeypatch):
    import app.services.processing as proc
    monkeypatch.setattr(proc, "chunk_segments", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    r = upload(client, "x.txt", b"Some perfectly fine text that will hit a simulated crash in processing.")
    doc = client.get(f"/api/documents/{r.get_json()['results'][0]['document_id']}").get_json()["document"]
    assert doc["status"] == "failed" and "boom" not in doc["error"] and doc["chunk_count"] == 0


def test_interrupted_processing_marked_failed_on_start(data_dir, app, client):
    from app import create_app
    from app.db import connect
    db = connect(app.config["DB_PATH"])
    db.execute("INSERT INTO documents(filename, stored_name, file_type, sha256, status, created_at, updated_at) "
               "VALUES ('z.txt','z.txt','txt','abc','processing','t','t')")
    db.commit()
    app2 = create_app({"DATA_DIR": data_dir, "SYNC_PROCESSING": True})
    doc = app2.test_client().get("/api/documents").get_json()["documents"][0]
    assert doc["status"] == "failed" and "interrupted" in doc["error"]


def test_database_backup_before_migration(tmp_path):
    import sqlite3
    from app import db as dbmod
    p = tmp_path / "old" / "maevon.db"
    p.parent.mkdir()
    c = sqlite3.connect(p)
    c.executescript(dbmod.MIGRATIONS[0])
    c.execute("PRAGMA user_version = 1")
    c.execute("INSERT INTO collections(name, created_at, updated_at) VALUES ('keep me','t','t')")
    c.commit(); c.close()
    dbmod.MIGRATIONS.append("CREATE TABLE IF NOT EXISTS extra (id INTEGER);")
    try:
        dbmod.init_db(p)
        assert (p.parent / "maevon.bak-v1").exists()
        c = sqlite3.connect(p)
        assert c.execute("PRAGMA user_version").fetchone()[0] == 2
        assert c.execute("SELECT name FROM collections").fetchone()[0] == "keep me"
    finally:
        dbmod.MIGRATIONS.pop()


def test_locked_key_mode_hides_and_protects_key(client, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_LOCKEDKEYLOCKEDKEY123456")
    monkeypatch.setenv("MAEVON_LOCK_KEY", "1")
    ai = client.get("/api/settings").get_json()["ai"]
    assert ai["key_locked"] is True and ai["configured"] is True and ai["key_hint"] == ""
    assert client.put("/api/settings/api-key", json={"api_key": "gsk_ANOTHERKEYANOTHERKEY12345"}).status_code == 403
    assert client.delete("/api/settings/api-key").status_code == 403
    import os
    assert os.environ["GROQ_API_KEY"] == "gsk_LOCKEDKEYLOCKEDKEY123456"
    assert "LOCKEDKEY" not in client.get("/api/settings").get_data(as_text=True)
