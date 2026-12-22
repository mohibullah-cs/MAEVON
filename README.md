MAEVON

Personal AI Knowledge & Research Assistant

Your knowledge. Organized, searchable, and intelligent.

MAEVON is an AI-powered knowledge assistant that transforms personal documents into a searchable knowledge workspace. It combines document processing, semantic search, evidence-based research and AI conversations to help users find, understand and work with information more effectively.

Created by Mohib Ullah.

---

1. Features

- Dashboard: Workspace statistics, activity charts, quick actions and recent activity.
- AI Assistant: Streaming conversations, chat history, collection-based answers and clickable source citations.
- Knowledge Library: Upload, organize, process and manage PDF, DOCX and TXT documents.
- Research Workspace: Generate summaries, key findings, verified quotations and research follow-ups.
- Semantic Search: Retrieve relevant passages with relevance scoring, highlighted excerpts and filters.
- Collections: Organize documents into structured knowledge groups.
- Sources & History: Explore retrieved passages, source origins and previous activities.
- Settings: Configure AI models, Groq API credentials, retrieval preferences and interface options.
- Responsive Interface: Dedicated desktop and mobile experiences.

2. Technology Stack

Component| Technology
Backend| Python, Flask
Database| SQLite
Vector Search| NumPy, Cosine Similarity
Document Processing| pypdf, python-docx
AI Integration| Groq API
Frontend| Vanilla JavaScript
Styling| Custom CSS
Testing| pytest, Playwright

3. Architecture

MAEVON follows a modular application architecture.

MAEVON/
├── run.py
├── requirements.txt
├── .env.example
├── app/
│   ├── __init__.py
│   ├── config.py
│   ├── db.py
│   ├── routes/
│   ├── services/
│   ├── templates/
│   └── static/
├── tests/
└── data/
    ├── maevon.db
    ├── uploads/
    └── logs/

The application separates HTTP routes, business logic, document processing, database operations and frontend components to support maintainability and future development.

4. Knowledge & AI Engine

MAEVON uses a Retrieval-Augmented Generation (RAG) pipeline to connect AI responses with uploaded documents.

Processing workflow:

1. Document upload and validation.
2. Text extraction and normalization.
3. Sentence-aware text chunking.
4. Hashed n-gram vector generation.
5. Similarity-based passage retrieval.
6. Evidence-grounded AI response generation.
7. Citation validation and source attribution.

Its retrieval system combines cosine similarity with query-term coverage to identify relevant passages.

MAEVON also distinguishes between document-grounded questions, general-knowledge questions and questions without sufficient supporting evidence.

5. Engineering Decisions

- Lightweight retrieval: NumPy-based hashed n-gram representations avoid heavyweight neural embedding dependencies.
- SQLite storage: Document records, passages and vectors are maintained in one database.
- Versioned migrations: Database upgrades include backups before schema changes.
- Modular design: Independent services simplify testing, maintenance and future extensions.
- Source transparency: Responses can expose the passages used to support generated answers.

6. Configuration

MAEVON uses environment variables for application configuration.

Variable| Purpose
"GROQ_API_KEY"| AI provider authentication
"GROQ_MODEL"| Default language model
"MAEVON_HOST"| Server bind address
"MAEVON_PORT"| Server port
"MAEVON_MAX_UPLOAD_MB"| Upload size limit
"MAEVON_DATA_DIR"| Data storage location

The default upload limit is 25 MB per file. API credentials are intended to remain server-side and outside the public repository.

7. Installation

Requirements: Python 3.10 or newer. Python 3.13 is the tested version.

On Windows:

install.bat
run.bat

The application runs locally at:

http://127.0.0.1:5000

Dependencies are listed in "requirements.txt". The ".env.example" file provides the environment configuration template.

8. Security & Limitations

MAEVON includes environment-based secret configuration, masked API-key presentation, upload validation, randomized filenames, security headers and application error handling.

Current limitations:

- Single-user architecture; independent accounts and multi-user isolation are not implemented.
- No formal security audit has been completed.
- Hosted local storage requires persistent infrastructure.
- Scanned PDFs and OCR are not supported.
- Hashed n-gram retrieval is not equivalent to contextual neural embeddings.
- Python 3.14 compatibility remains unverified.

Public multi-user deployment requires additional authentication, authorization, data isolation and secure storage.

9. Future Direction

MAEVON's development vision includes:

- Secure multi-user workspaces.
- Advanced knowledge retrieval.
- Scalable database and document storage.
- Expanded AI integrations.
- Improved research and analytical capabilities.

10. Credits

MAEVON — Personal AI Knowledge & Research Assistant

Created by Mohib Ullah.

Built with Python, Flask, SQLite, NumPy, JavaScript and Groq.

Making personal knowledge more accessible, connected and useful.
