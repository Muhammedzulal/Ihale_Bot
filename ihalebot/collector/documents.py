"""Şartname / ilan dokümanlarından (PDF, DOCX, TXT, HTML) metin çıkarma.

Taranmış (görüntü tabanlı) PDF dosyaları için opsiyonel Tesseract OCR yedeği içerir.
"""
from __future__ import annotations

import io
import logging
import shutil
from pathlib import Path

from .parser import clean_text, html_to_text

log = logging.getLogger(__name__)


def ocr_available() -> dict:
    """Opsiyonel Tesseract OCR ortamının hazır olup olmadığını kontrol eder."""
    has_pytesseract = False
    has_tesseract = bool(shutil.which("tesseract"))
    langs: list[str] = []
    try:
        import pytesseract  # noqa: F401
        has_pytesseract = True
        try:
            pytesseract.get_tesseract_version()
            has_tesseract = True
            langs = list(pytesseract.get_languages(config="") or [])
        except Exception:  # noqa: BLE001
            pass
    except ImportError:
        pass

    hazir = has_pytesseract and has_tesseract
    if hazir:
        mesaj = "OCR (Tesseract) hazır" + ("" if "tur" in langs else " (uyarı: 'tur' dil paketi yüklü değil, 'eng' kullanılacak)")
    elif not has_pytesseract:
        mesaj = "OCR opsiyonel: `pip install pytesseract` ve sistemde Tesseract OCR kurulumu gerekir."
    else:
        mesaj = "pytesseract yüklü ancak sistemde `tesseract` çalıştırılabilir dosyası bulunamadı."
    return {
        "hazir": hazir,
        "pytesseract": has_pytesseract,
        "tesseract": has_tesseract,
        "diller": langs,
        "mesaj": mesaj,
    }


def _render_pdf_images(data: bytes, max_pages: int = 30, resolution: int = 200) -> list:
    """PDF sayfalarını PIL Image listesine dönüştürür (önce pdfplumber, olmazsa pdf2image)."""
    try:
        import pdfplumber
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            return [p.to_image(resolution=resolution).original for p in pdf.pages[:max_pages]]
    except Exception as e:  # noqa: BLE001
        log.debug("pdfplumber görüntü dönüştürme başarısız: %s", e)
    try:
        from pdf2image import convert_from_bytes
        return list(convert_from_bytes(data, dpi=resolution, first_page=1, last_page=max_pages))
    except Exception as e:  # noqa: BLE001
        log.debug("pdf2image başarısız: %s", e)
    return []


def ocr_pdf_to_text(data: bytes, lang: str = "tur+eng", max_pages: int = 30, resolution: int = 200) -> str:
    """Taranmış PDF sayfalarından Tesseract OCR ile metin çıkarır (opsiyonel)."""
    try:
        import pytesseract
    except ImportError:
        log.info("OCR atlandı: pytesseract kurulu değil.")
        return ""

    images = _render_pdf_images(data, max_pages=max_pages, resolution=resolution)
    if not images:
        return ""

    texts: list[str] = []
    active_lang = lang
    for idx, img in enumerate(images, 1):
        try:
            texts.append(pytesseract.image_to_string(img, lang=active_lang) or "")
        except Exception as e:  # noqa: BLE001
            # Türkçe dil paketi yoksa İngilizceye düş
            if active_lang != "eng" and "tur" in active_lang:
                log.warning("OCR '%s' dili başarısız (%s); 'eng' ile yeniden deneniyor.", active_lang, e)
                active_lang = "eng"
                try:
                    texts.append(pytesseract.image_to_string(img, lang=active_lang) or "")
                    continue
                except Exception as e2:  # noqa: BLE001
                    log.warning("OCR sayfa %d başarısız: %s", idx, e2)
                    break
            log.warning("OCR sayfa %d başarısız: %s", idx, e)
            break
    return clean_text("\n".join(texts))


def _pdf_extract(data: bytes, use_ocr: bool = True, ocr_lang: str = "tur+eng") -> tuple[str, str, str | None]:
    """(metin, yontem, uyari) döndürür."""
    try:
        import pdfplumber
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            pages = [(p.extract_text() or "") for p in pdf.pages]
        text = clean_text("\n".join(pages))
        if text:
            return text, "pdfplumber", None
    except Exception as e:  # noqa: BLE001
        log.warning("pdfplumber başarısız: %s", e)

    for mod in ("pypdf", "PyPDF2"):
        try:
            lib = __import__(mod)
            reader = lib.PdfReader(io.BytesIO(data))
            text = clean_text("\n".join((p.extract_text() or "") for p in reader.pages))
            if text:
                return text, mod, None
        except ImportError:
            continue
        except Exception as e:  # noqa: BLE001
            log.warning("%s başarısız: %s", mod, e)

    if use_ocr:
        ocr_text = ocr_pdf_to_text(data, lang=ocr_lang)
        if ocr_text:
            return ocr_text, "ocr", None
        status = ocr_available()
        uyari = status["mesaj"] if not status["hazir"] else "OCR denendi ancak metin okunamadı."
        log.warning("PDF'den metin çıkarılamadı (taranmış PDF olabilir). %s", uyari)
        return "", "bos", uyari

    log.warning("PDF'den metin çıkarılamadı; taranmış (görüntü) bir PDF olabilir, OCR gerekir.")
    return "", "bos", "Taranmış PDF olabilir; OCR seçeneğini etkinleştirin."


def pdf_to_text(data: bytes, use_ocr: bool = True, ocr_lang: str = "tur+eng") -> str:
    """Önce pdfplumber, olmazsa pypdf/PyPDF2, metin boşsa opsiyonel Tesseract OCR dener."""
    text, _, _ = _pdf_extract(data, use_ocr=use_ocr, ocr_lang=ocr_lang)
    return text


def docx_to_text(data: bytes) -> str:
    import docx  # python-docx
    d = docx.Document(io.BytesIO(data))
    parts = [p.text for p in d.paragraphs]
    for table in d.tables:
        for row in table.rows:
            parts.append("\t".join(c.text for c in row.cells))
    return clean_text("\n".join(parts))


def extract_text_with_info(data: bytes, filename: str, use_ocr: bool = True, ocr_lang: str = "tur+eng") -> dict:
    """Metinle birlikte kullanılan çıkarma yöntemini ve olası OCR uyarısını döndürür."""
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        text, yontem, uyari = _pdf_extract(data, use_ocr=use_ocr, ocr_lang=ocr_lang)
        return {"metin": text, "yontem": yontem, "ocr_kullanildi": yontem == "ocr", "uyari": uyari}
    if ext == ".docx":
        return {"metin": docx_to_text(data), "yontem": "docx", "ocr_kullanildi": False, "uyari": None}
    if ext in (".html", ".htm"):
        return {"metin": html_to_text(data.decode("utf-8", errors="ignore")), "yontem": "html",
                "ocr_kullanildi": False, "uyari": None}
    if ext in (".txt", ".md", ""):
        return {"metin": clean_text(data.decode("utf-8", errors="ignore")), "yontem": "text",
                "ocr_kullanildi": False, "uyari": None}
    raise ValueError(f"Desteklenmeyen dosya türü: {ext} (pdf, docx, html, txt desteklenir)")


def extract_text(data: bytes, filename: str, use_ocr: bool = True, ocr_lang: str = "tur+eng") -> str:
    return extract_text_with_info(data, filename, use_ocr=use_ocr, ocr_lang=ocr_lang)["metin"]


def extract_file(path: str | Path, use_ocr: bool = True, ocr_lang: str = "tur+eng") -> str:
    p = Path(path)
    return extract_text(p.read_bytes(), p.name, use_ocr=use_ocr, ocr_lang=ocr_lang)
