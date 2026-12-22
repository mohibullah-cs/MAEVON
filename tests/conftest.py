import io
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import create_app  # noqa: E402

TXT_SAMPLE = (
    "Quarterly Security Policy\n\n"
    "All employees must rotate their passwords every ninety days. Multi-factor authentication is mandatory "
    "for access to the production network. Lost laptops must be reported to the security team within four hours.\n\n"
    "Vacation Policy\n\n"
    "Full-time staff accrue twenty-five days of paid vacation per year. Unused vacation days may be carried "
    "over until the end of March, after which they expire."
)


def make_pdf(pages: list[str]) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for text in pages:
        y = 800
        for line in text.split("\n"):
            c.drawString(60, y, line)
            y -= 16
        c.showPage()
    c.save()
    return buf.getvalue()


def make_docx(paragraphs: list[str]) -> bytes:
    import docx

    d = docx.Document()
    for p in paragraphs:
        d.add_paragraph(p)
    t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text = "Metric"
    t.rows[0].cells[1].text = "Photosynthesis efficiency"
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


@pytest.fixture(autouse=True)
def no_network_query_expansion(monkeypatch, request):
    """Tests must never touch the real Groq API. Tests marked `real_expand` run the real
    expansion code, but only ever against the local mock server."""
    if request.node.get_closest_marker("real_expand"):
        return
    monkeypatch.setattr("app.services.rag.expand_query", lambda *a, **k: "")


@pytest.fixture()
def data_dir(tmp_path):
    return tmp_path / "data"


@pytest.fixture()
def app(data_dir, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr("app.config.ENV_PATH", data_dir.parent / "test.env")
    monkeypatch.setattr("app.services.settings.ENV_PATH", data_dir.parent / "test.env")
    return create_app({"DATA_DIR": data_dir, "SYNC_PROCESSING": True, "TESTING": True, "MAX_UPLOAD_MB": 1,
                       "MAX_UPLOAD_BYTES": 1024 * 1024})


@pytest.fixture()
def client(app):
    return app.test_client()


def upload(client, name, data, **form):
    return client.post("/api/documents", data={"files": (io.BytesIO(data), name), **form},
                       content_type="multipart/form-data")


@pytest.fixture()
def txt_doc(client):
    r = upload(client, "policies.txt", TXT_SAMPLE.encode())
    assert r.status_code == 200, r.get_json()
    return r.get_json()["results"][0]["document_id"]
