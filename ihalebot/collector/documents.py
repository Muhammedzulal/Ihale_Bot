"""Şartname / ilan dokümanlarından (PDF, DOCX, TXT, HTML) metin çıkarma."""
from __future__ import annotations

import io
import logging
from pathlib import Path

from .parser import clean_text, html_to_text

log = logging.getLogger(__name__)


def pdf_to_text(data: bytes) -> str:
    """Önce pdfplumber (tablo ve düzen için daha iyi), olmazsa PyPDF2 / pypdf denenir."""
    try:
        import pdfplumber
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            pages = [(p.extract_text() or "") for p in pdf.pages]
        text = "\n".join(pages)
        if text.strip():
            return clean_text(text)
    except Exception as e:  # noqa: BLE001
        log.warning("pdfplumber başarısız: %s", e)
    for mod in ("pypdf", "PyPDF2"):
        try:
            lib = __import__(mod)
            reader = lib.PdfReader(io.BytesIO(data))
            return clean_text("\n".join((p.extract_text() or "") for p in reader.pages))
        except ImportError:
            continue
        except Exception as e:  # noqa: BLE001
            log.warning("%s başarısız: %s", mod, e)
    log.warning("PDF'den metin çıkarılamadı; taranmış (görüntü) bir PDF olabilir, OCR gerekir.")
    return ""


def docx_to_text(data: bytes) -> str:
    import docx  # python-docx
    d = docx.Document(io.BytesIO(data))
    parts = [p.text for p in d.paragraphs]
    for table in d.tables:
        for row in table.rows:
            parts.append("\t".join(c.text for c in row.cells))
    return clean_text("\n".join(parts))


def extract_text(data: bytes, filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        return pdf_to_text(data)
    if ext == ".docx":
        return docx_to_text(data)
    if ext in (".html", ".htm"):
        return html_to_text(data.decode("utf-8", errors="ignore"))
    if ext in (".txt", ".md", ""):
        return clean_text(data.decode("utf-8", errors="ignore"))
    raise ValueError(f"Desteklenmeyen dosya türü: {ext} (pdf, docx, html, txt desteklenir)")


def extract_file(path: str | Path) -> str:
    p = Path(path)
    return extract_text(p.read_bytes(), p.name)
