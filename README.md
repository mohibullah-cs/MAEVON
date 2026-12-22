# MAEVON

**A personal AI knowledge assistant.** Upload your documents, organize them, search by meaning, run
evidence-based research and chat with an assistant that answers from *your* files and cites its sources.

*Created by Mohib Ullah.*

---

## 1. Features

- **Dashboard** with real statistics, 14-day activity chart, quick actions and recent activity.
- **AI Assistant**: streaming chat, stop button, copy, rename, clear, history, collection scope, suggested questions, and clickable citations (S1, S2 ...) that reveal the exact passage used.
- **Knowledge Library**: drag-and-drop upload (PDF, DOCX, TXT) with progress, validation, processing status, passage counts, collections, re-indexing and safe deletion.
- **Research Workspace**: summary, key findings, verbatim quotations and follow-ups. Retrieved evidence is shown separately from generated analysis, and quotations that cannot be found in your documents are removed automatically.
- **Semantic Search** with highlighted excerpts, relevance, filters (collection, type, strictness).
- **Collections**, **Sources** (every passage MAEVON used, with origin) and **History** (conversations, research, searches).
- **Settings**: profile, accent colour, text size, Groq key (masked), model, connection test, chunking and retrieval options.
- Responsive layout with a separate mobile experience (drawer menu, bottom navigation).

## 2. Technology stack

| Layer | Choice |
|---|---|
| Backend | Python, Flask (blueprints, application factory) |
| Database | SQLite (WAL mode, versioned migrations, automatic backup before an upgrade) |
| Vector search | Embeddings stored in SQLite, cosine similarity with NumPy (see design notes) |
| Extraction | `pypdf` (PDF), `python-docx` (DOCX), built-in (TXT) |
| LLM | Groq API (OpenAI-compatible REST) via `requests`, with streaming |
| Frontend | Vanilla JavaScript single-page app, hand-written CSS, Inter font (bundled, works offline) |
| Tests | `pytest` (backend + mock Groq server) and a Playwright browser script |

## 3. Project structure

```
MAEVON/
  run.py                  start the app (used by run.bat)
  install.bat / run.bat   Windows installer and launcher
  selfcheck.py            quick installation check
  requirements.txt        pinned, tested versions
  requirements-flexible.txt   fallback used only if the pins cannot install
  .env.example            configuration template
  app/
    __init__.py           application factory, security headers, error handling
    config.py  db.py  utils.py
    routes/               HTTP API: documents, collections, chat, research, search, system
    services/             extraction, chunking, embeddings, vectorstore, rag, groq_client,
                          processing (ingestion pipeline), settings
    templates/app.html    application shell
    static/               css/, js/ (one file per area), img/brand/ (logo), fonts/
  tests/                  pytest suite, mock Groq server, optional browser test
  data/                   created on first run: maevon.db, uploads/, logs/
```

## 4. Python requirements

Python **3.10 or newer**. The packages are listed in `requirements.txt`. The test suite was run on
**Python 3.13**; see *Known limitations* about Python 3.14.

## 5. Installation (Windows)

1. Install Python from <https://www.python.org/downloads/>. On the first screen tick **"Add python.exe to PATH"**.
2. Unzip MAEVON to a simple folder such as `C:\MAEVON` (avoid OneDrive and read-only folders).
3. Double-click **`install.bat`**. It creates a private virtual environment (`.venv`), installs the packages, creates `.env` and runs a self-check. Nothing is installed globally.
4. Double-click **`run.bat`**. Your browser opens at <http://127.0.0.1:5000>.

Using VS Code instead: open the folder, then in the terminal run `install.bat`, and start with `run.bat`
(or `.venv\Scripts\python run.py`). Select `.venv\Scripts\python.exe` as the interpreter.

## 6. Environment configuration

`.env` (created from `.env.example`):

| Variable | Purpose | Default |
|---|---|---|
| `GROQ_API_KEY` | Your Groq key (required only for AI answers) | none |
| `GROQ_MODEL` | Default chat model, also editable in Settings | `llama-3.3-70b-versatile` |
| `MAEVON_HOST` / `MAEVON_PORT` | Where the server listens | `127.0.0.1` / `5000` |
| `MAEVON_MAX_UPLOAD_MB` | Per-file upload limit | `25` |
| `MAEVON_DATA_DIR` | Where database and files are kept | `data` |

## 7. Groq API key

1. Create a free key at <https://console.groq.com/keys>.
2. Either open **Settings, AI configuration** and paste it there, or put it after `GROQ_API_KEY=` in `.env`.
3. Press **Test connection**. If the default model is retired, press **Load models** and pick another; model names are never hard-wired.

The key is stored only in `.env`, is masked in the interface (`gsk_••••••••••abcd`), is never returned to the browser, and is removed from log files. MAEVON starts and works without a key: you can upload, search and read retrieved passages; only written answers and research analysis need the key.

## 8. Running

`run.bat`, then keep the black window open while you use MAEVON (Ctrl+C stops it). Your data lives in the `data` folder, so it survives restarts. To back up, copy that folder.

## 9. Uploading documents

Open **Knowledge Library**, drag files onto the drop area (or click it). Supported: PDF with selectable text, DOCX, TXT, up to 25 MB each. Each file shows *Processing*, then *Ready* with its passage count. A file that cannot be read shows *Failed* with the reason, and is never reported as ready. Identical files are detected and not stored twice.

## 10. How the RAG pipeline works

1. **Upload**: type, size and file signature are validated; the file is stored under a random name.
2. **Extraction and cleaning**: text (and page numbers for PDFs) is extracted; hyphenated line breaks, control characters and stray whitespace are cleaned.
3. **Chunking**: sentence-aware chunks (default 900 characters, 150 overlap) that never span PDF pages, so page numbers are exact.
4. **Embedding and storage**: each chunk gets a vector, stored with its document, page and position in SQLite.
5. **Retrieval**: a question is embedded and compared with all passages (optionally limited to a collection, document or file type). Candidates are re-ranked by a blend of vector similarity and query-term coverage, filtered by a similarity threshold, and limited per document.
6. **Mode decision**: *grounded* (passages found), *general knowledge* (no document intent), or *no support / empty library* (you asked about your documents but nothing relevant exists). In the last case MAEVON answers with a fixed message and **does not call the model**, so nothing can be invented.
7. **Prompt and answer**: numbered passages are given to the model with instructions to use only them and cite `[S1]`.
8. **Citations**: after generation, citation markers pointing to non-existent passages are removed, and only passages actually cited are labelled as cited. Page numbers are shown only for PDFs where they are known.

### Design decisions

- **Embeddings.** Neural embedding libraries (PyTorch / ONNX) do not reliably publish wheels for the newest Python versions and need large downloads. MAEVON uses a deterministic local *hashed n-gram* embedder (words, word pairs, sub-word fragments) built on NumPy only. It is fast, private, offline and installs everywhere. It matches *vocabulary and word forms*, not deep meaning; optional **AI query expansion** adds synonyms when a Groq key is present.
- **Vector store.** A personal library is thousands of passages, so brute-force cosine search in NumPy over SQLite-stored vectors is instant, supports every filter with plain SQL, and deleting a document removes its vectors in one transaction (`ON DELETE CASCADE`). Chroma/FAISS would add native dependencies without a benefit at this scale. Use **Re-index all** after changing chunk settings.
- **Database upgrades** are versioned; an existing database is copied to `maevon.bak-vN` before a migration and is never overwritten.

## 11. Troubleshooting

| Problem | Fix |
|---|---|
| `Python was not found` | Reinstall Python and tick *Add python.exe to PATH*; or try `py -3 --version` in a terminal. |
| Package installation fails | Check your internet/proxy. On a very new Python release install Python 3.13 and rerun `install.bat`. |
| Port already in use | Add `MAEVON_PORT=5050` to `.env`. |
| "Groq rejected the API key" | Re-paste the key in Settings; keys start with `gsk_`. |
| "model isn't available" | Settings, AI configuration, **Load models**, choose one. |
| Document shows *Failed* | Read the reason on the document. Scanned PDFs need text (OCR is not supported). Use **Re-index** to retry. |
| Search misses something | Lower *Similarity threshold* in Settings, use *Broad* matching, or rephrase with words from the document. |
| Server problems | See `data\logs\maevon.log` (contains no secrets). |

Run the checks yourself: `.venv\Scripts\python selfcheck.py` and, for developers, `pip install -r requirements-dev.txt` then `pytest`.

## 12. Known limitations

- **Python 3.14**: the pinned versions were tested on Python 3.13 only. `install.bat` falls back to flexible versions and runs a self-check, but 3.14 compatibility of NumPy and lxml (needed by python-docx) was **not verified**. If installation fails, use Python 3.13.
- **Single-user, local app. There is no login**: anyone who can reach the server sees all data. It listens on `127.0.0.1` only; do not expose it to a network. It has had no formal security review.
- **Semantic search is lexical-semantic**, not a neural model (see design decisions). Typos and completely different wording can be missed.
- **No OCR**: scanned PDFs are rejected with a clear message. Legacy `.doc` files are not supported.
- Real Groq calls could not be made while developing (no network access/key in the build environment). The Groq client was tested against a local mock server that implements the same REST and streaming format, and against error responses. Please run **Test connection** once with your key.
- DOCX files have no page numbers, so none are shown for them.

## 13. Logo and branding

The logo geometry comes from your supplied logo, recoloured purple/lavender (the gold accent is replaced to match the purple theme); the wordmark is cut from your image. Replace the files in `app/static/img/brand/` (`maevon-mark.svg`, `maevon-wordmark.png`, `favicon.svg`) to change the branding without touching code.

## 14. Credit

MAEVON, created by **Mohib Ullah**. Inter font by the Inter Project Authors (SIL Open Font License).
