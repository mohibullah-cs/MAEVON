"""Text extraction (PDF / DOCX / TXT) and text cleaning."""
from __future__ import annotations

import logging
import re
import unicodedata
import zipfile
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("maevon.extract")


class ExtractionError(Exception):
    """Raised with a message that is safe to show to the user."""


@dataclass
class Segment:
    page: int | None
    text: str


def extract_text(path: Path, file_type: str) -> list[Segment]:
    if file_type == "pdf":
        segments = _extract_pdf(path)
    elif file_type == "docx":
        segments = _extract_docx(path)
    elif file_type == "txt":
        segments = _extract_txt(path)
    else:
        raise ExtractionError("Unsupported file type.")
    cleaned = [Segment(s.page, clean_text(s.text)) for s in segments]
    cleaned = [s for s in cleaned if s.text]
    if not cleaned:
        raise ExtractionError("No readable text was found in this file.")
    return cleaned


def _extract_txt(path: Path) -> list[Segment]:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            if enc == "utf-16" and "\x00" in text:
                continue
            return [Segment(None, text)]
        except (UnicodeDecodeError, UnicodeError):
            continue
    raise ExtractionError("The text file's encoding could not be read.")


def _extract_pdf(path: Path) -> list[Segment]:
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as exc:  # pragma: no cover
        raise ExtractionError("PDF support is not installed (pypdf).") from exc
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            try:
                ok = reader.decrypt("")
            except Exception:
                ok = 0
            if not ok:
                raise ExtractionError("This PDF is password-protected and cannot be read.")
        segments: list[Segment] = []
        for number, page in enumerate(reader.pages, start=1):
            try:
                text = page.extract_text() or ""
            except Exception:
                log.warning("Could not read page %d of %s", number, path.name, exc_info=True)
                text = ""
            segments.append(Segment(number, text))
    except ExtractionError:
        raise
    except PdfReadError as exc:
        raise ExtractionError("This PDF appears to be damaged and could not be read.") from exc
    except Exception as exc:
        log.warning("PDF extraction failed for %s", path.name, exc_info=True)
        raise ExtractionError("This PDF could not be read.") from exc
    if not any(s.text.strip() for s in segments):
        raise ExtractionError(
            "No selectable text found. This looks like a scanned PDF; OCR is not supported yet."
        )
    return segments


def _extract_docx(path: Path) -> list[Segment]:
    try:
        import docx
    except ImportError as exc:  # pragma: no cover
        raise ExtractionError("Word support is not installed (python-docx).") from exc
    try:
        document = docx.Document(str(path))
        parts: list[str] = []
        try:
            blocks = list(document.iter_inner_content())
        except AttributeError:  # older python-docx
            blocks = list(document.paragraphs) + list(document.tables)
        for block in blocks:
            if hasattr(block, "rows"):
                for row in block.rows:
                    cells = []
                    for cell in row.cells:
                        t = cell.text.strip()
                        if t and t not in cells:
                            cells.append(t)
                    if cells:
                        parts.append(" | ".join(cells))
            else:
                parts.append(block.text)
        return [Segment(None, "\n".join(parts))]
    except (zipfile.BadZipFile, KeyError) as exc:
        raise ExtractionError("This Word document appears to be damaged.") from exc
    except Exception as exc:
        log.warning("DOCX extraction failed for %s", path.name, exc_info=True)
        raise ExtractionError("This Word document could not be read.") from exc


_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00ad", "")
    text = _CONTROL.sub("", text)
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # re-join hyphenated line breaks
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    # single newlines inside a paragraph become spaces; blank lines separate paragraphs
    text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)
    text = re.sub(r"\n{2,}", "\n\n", text)
    return text.strip()
