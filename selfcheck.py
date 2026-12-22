"""Quick installation check:  python selfcheck.py
Starts MAEVON in a temporary folder, indexes a sample text, searches it and exits."""
import io
import sys
import tempfile
from pathlib import Path

print("Python", sys.version.split()[0])
try:
    import docx, flask, numpy, pypdf, requests  # noqa: F401,E401
except ImportError as exc:
    print("MISSING PACKAGE:", exc, "\nRun install.bat again.")
    sys.exit(1)
from importlib.metadata import version
print("Packages: Flask", version("flask"), "| NumPy", version("numpy"), "| pypdf", version("pypdf"))

from app import create_app  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    app = create_app({"DATA_DIR": Path(tmp) / "data", "SYNC_PROCESSING": True})
    c = app.test_client()
    text = b"MAEVON self check. Employees receive twenty five days of paid vacation every year."
    r = c.post("/api/documents", data={"files": (io.BytesIO(text), "check.txt")}, content_type="multipart/form-data")
    assert r.status_code == 200, r.get_json()
    hits = c.post("/api/search", json={"query": "how many vacation days"}).get_json()["results"]
    assert hits and "vacation" in hits[0]["text"], "search returned nothing"
    assert c.get("/").status_code == 200
    import logging
    for h in list(logging.getLogger("maevon").handlers):
        h.close()
print("Self check passed: upload, text extraction, indexing, search and web page all work.")
